"""
Cortex Model Adapters
---
Unified interface for OpenAI, Anthropic, and Ollama with auto-failover.
"""
from __future__ import annotations

import asyncio
import time
import json
from dataclasses import dataclass, field
from typing import AsyncGenerator, Any

from cortex.utils.logger import log


@dataclass
class ToolCall:
    """A tool call requested by the model."""
    id: str
    name: str
    arguments: dict


@dataclass
class ModelResponse:
    """Unified model response."""
    content: str
    model: str
    provider: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0
    cost_usd: float = 0.0


@dataclass
class UsageTracker:
    """Tracks cumulative token usage and costs."""
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost_usd: float = 0.0
    total_requests: int = 0
    requests_by_model: dict[str, int] = field(default_factory=dict)

    def record(self, resp: ModelResponse):
        self.total_input_tokens += resp.input_tokens
        self.total_output_tokens += resp.output_tokens
        self.total_cost_usd += resp.cost_usd
        self.total_requests += 1
        key = f"{resp.provider}/{resp.model}"
        self.requests_by_model[key] = self.requests_by_model.get(key, 0) + 1

    def summary(self) -> dict:
        return {
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "total_requests": self.total_requests,
            "requests_by_model": dict(self.requests_by_model),
        }


# ── Pricing (USD per 1K tokens) ─────────────────────────────────
PRICING = {
    # OpenAI
    "gpt-4o":           {"input": 0.0025, "output": 0.01},
    "gpt-4o-mini":      {"input": 0.00015, "output": 0.0006},
    "gpt-4.5-preview":  {"input": 0.075, "output": 0.15},
    # Anthropic
    "claude-opus-4-20250514":     {"input": 0.015, "output": 0.075},
    "claude-sonnet-4-20250514":  {"input": 0.003, "output": 0.015},
    "claude-haiku-3":   {"input": 0.00025, "output": 0.00125},
    # Groq (ultra-fast inference)
    "llama-3.3-70b-versatile":   {"input": 0.00059, "output": 0.00079},
    "llama-3.1-8b-instant":      {"input": 0.00005, "output": 0.00008},
    "mixtral-8x7b-32768":        {"input": 0.00024, "output": 0.00024},
    "gemma2-9b-it":              {"input": 0.0002, "output": 0.0002},
    "llama-3.3-70b-specdec":     {"input": 0.00059, "output": 0.00099},
    "deepseek-r1-distill-llama-70b": {"input": 0.00075, "output": 0.00099},
}


def _estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = PRICING.get(model, {"input": 0, "output": 0})
    return (input_tokens * prices["input"] + output_tokens * prices["output"]) / 1000


class ModelAdapter:
    """Unified model adapter with failover."""

    def __init__(self, provider: str, model: str, api_key: str,
                 base_url: str | None = None, temperature: float = 0.7,
                 max_tokens: int = 8192, fallback_models: list[str] | None = None):
        self.provider = provider
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.fallback_models = fallback_models or []
        self.usage = UsageTracker()
        self._clients: dict = {}

    def _get_openai_client(self, api_key: str | None = None, base_url: str | None = None):
        key = f"openai:{base_url or 'default'}"
        if key not in self._clients:
            from openai import AsyncOpenAI
            self._clients[key] = AsyncOpenAI(
                api_key=api_key or self.api_key,
                base_url=base_url or self.base_url,
            )
        return self._clients[key]

    def _get_anthropic_client(self, api_key: str | None = None):
        if "anthropic" not in self._clients:
            from anthropic import AsyncAnthropic
            self._clients["anthropic"] = AsyncAnthropic(
                api_key=api_key or self.api_key,
            )
        return self._clients["anthropic"]

    def _get_groq_client(self, api_key: str | None = None):
        """Groq uses an OpenAI-compatible async client."""
        if "groq" not in self._clients:
            import os
            try:
                from groq import AsyncGroq
                self._clients["groq"] = AsyncGroq(
                    api_key=api_key or self.api_key or os.environ.get("GROQ_API_KEY", ""),
                )
            except ImportError:
                raise ImportError(
                    "Groq provider requires 'groq' package. "
                    "Install it with: pip install groq"
                )
        return self._clients["groq"]

    async def chat(self, messages: list[dict], system: str = "", tools: list[Any] | None = None) -> ModelResponse:
        """Send a chat request with automatic failover."""
        models_to_try = [f"{self.provider}/{self.model}"] + self.fallback_models
        last_error = None

        for model_spec in models_to_try:
            try:
                resp = await self._call_model(model_spec, messages, system, tools)
                self.usage.record(resp)
                return resp
            except Exception as e:
                last_error = e
                log.warning(f"[yellow]Model {model_spec} failed: {e}, trying fallback...[/]")
                await asyncio.sleep(0.5)

        raise RuntimeError(f"All models failed. Last error: {last_error}")

    async def chat_stream(self, messages: list[dict], system: str = "", tools: list[Any] | None = None) -> AsyncGenerator[str | ToolCall, None]:
        """Stream a chat response token by token or yield a tool call."""
        model_spec = f"{self.provider}/{self.model}"
        provider, model = self._parse_model_spec(model_spec)

        max_retries = 2
        for attempt in range(max_retries + 1):
            try:
                if provider in ("openai", "ollama"):
                    async for chunk in self._stream_openai(model, messages, system, provider, tools):
                        yield chunk
                elif provider == "anthropic":
                    async for chunk in self._stream_anthropic(model, messages, system, tools):
                        yield chunk
                elif provider == "groq":
                    async for chunk in self._stream_groq(model, messages, system, tools):
                        yield chunk
                else:
                    resp = await self.chat(messages, system, tools)
                    if resp.tool_calls:
                        for tc in resp.tool_calls:
                            yield tc
                    yield resp.content
                return  # success — exit retry loop
            except Exception as e:
                err_str = str(e).lower()
                is_connection_err = any(k in err_str for k in (
                    "connection", "network", "timeout", "reset", "eof",
                    "remotedisconnected", "remote disconnected", "stream",
                    "connectionerror", "read error",
                ))
                if is_connection_err and attempt < max_retries:
                    wait = 1.5 ** attempt
                    log.warning(f"[yellow]Stream connection error (attempt {attempt+1}/{max_retries+1}), retrying in {wait:.1f}s: {e}[/]")
                    await asyncio.sleep(wait)
                    continue
                # Non-retriable or last attempt — re-raise
                raise

    def _parse_model_spec(self, spec: str) -> tuple[str, str]:
        if "/" in spec:
            parts = spec.split("/", 1)
            return parts[0], parts[1]
        return self.provider, spec

    async def _call_model(self, model_spec: str, messages: list[dict], system: str, tools: list[Any] | None) -> ModelResponse:
        provider, model = self._parse_model_spec(model_spec)
        start = time.monotonic()

        if provider in ("openai", "ollama"):
            return await self._call_openai(model, messages, system, tools, start, provider)
        elif provider == "anthropic":
            return await self._call_anthropic(model, messages, system, tools, start)
        elif provider == "groq":
            return await self._call_groq(model, messages, system, tools, start)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

    async def _call_openai(self, model: str, messages: list[dict], system: str,
                           tools: list[Any] | None, start: float, provider: str = "openai") -> ModelResponse:
        import os
        base_url = "http://localhost:11434/v1" if provider == "ollama" else self.base_url
        api_key = self.api_key or os.environ.get("OPENAI_API_KEY", "")
        client = self._get_openai_client(api_key=api_key, base_url=base_url)

        full_messages = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)
        
        kwargs = {
            "model": model,
            "messages": full_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if tools:
            kwargs["tools"] = [t.to_openai() for t in tools]

        resp = await client.chat.completions.create(**kwargs)

        message = resp.choices[0].message
        content = message.content or ""
        
        tool_calls = []
        if message.tool_calls:
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                    args = args if isinstance(args, dict) else {}
                except:
                    args = {}
                tool_calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))

        usage = resp.usage
        input_t = usage.prompt_tokens if usage else 0
        output_t = usage.completion_tokens if usage else 0

        return ModelResponse(
            content=content,
            model=model,
            provider=provider,
            tool_calls=tool_calls,
            input_tokens=input_t,
            output_tokens=output_t,
            latency_ms=(time.monotonic() - start) * 1000,
            cost_usd=_estimate_cost(model, input_t, output_t),
        )

    async def _call_anthropic(self, model: str, messages: list[dict], system: str,
                              tools: list[Any] | None, start: float) -> ModelResponse:
        import os
        api_key = self.api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        client = self._get_anthropic_client(api_key=api_key)

        kwargs = {
            "model": model,
            "max_tokens": self.max_tokens,
            "system": system or "You are a helpful assistant.",
            "messages": messages,
            "temperature": self.temperature,
        }
        if tools:
            kwargs["tools"] = [t.to_anthropic() for t in tools]

        resp = await client.messages.create(**kwargs)

        content = ""
        tool_calls = []
        for block in resp.content:
            if block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=block.input))

        input_t = resp.usage.input_tokens if resp.usage else 0
        output_t = resp.usage.output_tokens if resp.usage else 0

        return ModelResponse(
            content=content,
            model=model,
            provider="anthropic",
            tool_calls=tool_calls,
            input_tokens=input_t,
            output_tokens=output_t,
            latency_ms=(time.monotonic() - start) * 1000,
            cost_usd=_estimate_cost(model, input_t, output_t),
        )

    async def _stream_openai(self, model: str, messages: list[dict], system: str,
                             provider: str = "openai", tools: list[Any] | None = None) -> AsyncGenerator[str | ToolCall, None]:
        # For simplicity in this iteration, if tools are provided we fall back to non-streaming
        # Getting partial tools via stream is very complex and unneeded for a basic agent.
        if tools:
            resp = await self._call_openai(model, messages, system, tools, time.monotonic(), provider)
            for tc in resp.tool_calls:
                yield tc
            if resp.content:
                yield resp.content
            return

        import os
        base_url = "http://localhost:11434/v1" if provider == "ollama" else self.base_url
        api_key = self.api_key or os.environ.get("OPENAI_API_KEY", "")
        client = self._get_openai_client(api_key=api_key, base_url=base_url)

        full_messages = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)

        stream = await client.chat.completions.create(
            model=model,
            messages=full_messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            stream=True,
        )

        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def _stream_anthropic(self, model: str, messages: list[dict],
                                system: str, tools: list[Any] | None = None) -> AsyncGenerator[str | ToolCall, None]:
        if tools:
            resp = await self._call_anthropic(model, messages, system, tools, time.monotonic())
            for tc in resp.tool_calls:
                yield tc
            if resp.content:
                yield resp.content
            return

        import os
        api_key = self.api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        client = self._get_anthropic_client(api_key=api_key)

        async with client.messages.stream(
            model=model,
            max_tokens=self.max_tokens,
            system=system or "You are a helpful assistant.",
            messages=messages,
            temperature=self.temperature,
        ) as stream:
            async for text in stream.text_stream:
                yield text

    async def _call_groq(self, model: str, messages: list[dict], system: str,
                         tools: list[Any] | None, start: float) -> ModelResponse:
        """Call Groq's API (OpenAI-compatible interface)."""
        import os
        api_key = self.api_key or os.environ.get("GROQ_API_KEY", "")
        client = self._get_groq_client(api_key=api_key)

        full_messages = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)

        kwargs: dict = {
            "model": model,
            "messages": full_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if tools:
            kwargs["tools"] = [t.to_openai() for t in tools]

        resp = await client.chat.completions.create(**kwargs)

        message = resp.choices[0].message
        content = message.content or ""

        tool_calls = []
        if hasattr(message, "tool_calls") and message.tool_calls:
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                    args = args if isinstance(args, dict) else {}
                except Exception:
                    args = {}
                tool_calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))

        usage = resp.usage
        input_t = usage.prompt_tokens if usage else 0
        output_t = usage.completion_tokens if usage else 0

        return ModelResponse(
            content=content,
            model=model,
            provider="groq",
            tool_calls=tool_calls,
            input_tokens=input_t,
            output_tokens=output_t,
            latency_ms=(time.monotonic() - start) * 1000,
            cost_usd=_estimate_cost(model, input_t, output_t),
        )

    async def _stream_groq(self, model: str, messages: list[dict], system: str,
                           tools: list[Any] | None = None) -> AsyncGenerator[str | ToolCall, None]:
        """Stream Groq responses (OpenAI-compatible streaming)."""
        if tools:
            resp = await self._call_groq(model, messages, system, tools, time.monotonic())
            for tc in resp.tool_calls:
                yield tc
            if resp.content:
                yield resp.content
            return

        import os
        api_key = self.api_key or os.environ.get("GROQ_API_KEY", "")
        client = self._get_groq_client(api_key=api_key)

        full_messages = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)

        try:
            stream = await client.chat.completions.create(
                model=model,
                messages=full_messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                stream=True,
            )

            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
                # Gracefully handle stream end signal
                if chunk.choices and chunk.choices[0].finish_reason in ("stop", "length"):
                    break
        except Exception as e:
            err_str = str(e).lower()
            # Classify as retriable connection errors
            if any(k in err_str for k in ("connection", "network", "timeout", "reset", "eof", "stream")):
                raise ConnectionError(f"Groq stream connection error: {e}") from e
            raise
