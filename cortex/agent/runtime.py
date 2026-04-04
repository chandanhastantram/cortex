"""
Cortex Agent Runtime — True Agentic Edition
---
Full ReAct+ loop with:
  • Explicit chain-of-thought reasoning (visible <think> steps)
  • Self-reflection & auto-correction after errors
  • Autonomous multi-step planning via GoalPlanner
  • Tool chaining across unlimited turns (capped at max_turns)
  • Persistent memory + RAG
"""
from __future__ import annotations

import json
import re
import time
from typing import AsyncGenerator

from cortex.config import CortexConfig
from cortex.agent.models import ModelAdapter, ModelResponse, ToolCall
from cortex.agent.memory import Memory
from cortex.agent.tools import Tool
from cortex.utils.logger import log

# ─── Agent System Prompt ──────────────────────────────────────────────────────
AGENTIC_SYSTEM_SUFFIX = """

## Agent Behaviour Rules
You are a fully autonomous AI agent. Follow these rules strictly:

1. **PLAN BEFORE ACTING**: For any task with multiple steps, call `plan_goal` first with a numbered list of steps. Then execute each step in order.

2. **USE TOOLS FREELY**: You have access to tools. Use them autonomously — don't ask the user for permission to run a command, write a file, or execute code.

3. **OBSERVE AND SELF-CORRECT**: After every tool call, read the result carefully. If you see `[ERROR]`, diagnose the issue and retry with a fix. Never give up after a single failure.

4. **THINK STEP BY STEP**: Before responding, think through the problem. Wrap internal reasoning in <think>...</think> tags. These are shown to the user as your thought process.

5. **CHAIN TOOLS**: Use multiple tools in sequence to complete complex tasks. Example: fetch a URL → extract data → write to file → confirm file exists.

6. **VERIFY YOUR WORK**: After creating files or running code, verify the result with `read_file` or `shell_exec` to confirm success.

7. **COMPLETE THE GOAL**: Don't stop until the task is actually done. A partial answer is a failure.
"""


class AgentRuntime:
    """
    The Cortex agent — true agentic version.
    Orchestrates planning, tool use, self-correction, and memory.
    """

    MAX_TURNS = 10          # maximum ReAct loop iterations
    MAX_RETRIES = 2         # self-correction retries on error
    SHOW_THINKING = True    # render <think> tags in terminal

    def __init__(self, config: CortexConfig):
        self.config = config
        self.persona = config.persona

        self.model = ModelAdapter(
            provider=config.model.provider,
            model=config.model.model,
            api_key=config.model.api_key,
            base_url=config.model.base_url,
            temperature=config.model.temperature,
            max_tokens=config.model.max_tokens,
            fallback_models=config.model.fallback_models,
        )

        self.memory = Memory(
            db_path=config.memory.db_path,
            max_context=config.memory.max_context_messages,
            rag_top_k=config.memory.rag_top_k,
        ) if config.memory.enabled else None

        self.tools: dict[str, Tool] = {}
        self._started = False

    # ─── Setup ──────────────────────────────────────────────────────────────

    def register_tool(self, tool: Tool):
        self.tools[tool.name] = tool
        log.debug(f"Tool registered: {tool.name}")

    def set_persona(self, persona: str):
        self.persona = persona

    def set_temperature(self, temperature: float):
        self.model.temperature = max(0.0, min(2.0, temperature))

    async def start(self):
        if self.memory:
            await self.memory.init()
        self._started = True
        log.info("[bold green]Agent runtime started[/]")

    async def stop(self):
        if self.memory:
            await self.memory.close()
        self._started = False

    # ─── System Prompt Builder ───────────────────────────────────────────────

    def _build_system(self, extra: str = "") -> str:
        system = self.persona + AGENTIC_SYSTEM_SUFFIX
        if extra:
            system += f"\n\n{extra}"
        return system

    # ─── Tool Error Detection ────────────────────────────────────────────────

    @staticmethod
    def _has_errors(tool_results: list[str]) -> bool:
        return any("[ERROR]" in r or "Error:" in r for r in tool_results)

    @staticmethod
    def _extract_thinking(text: str) -> tuple[str, str]:
        """Separate <think>...</think> from the final answer."""
        think_blocks = re.findall(r"<think>(.*?)</think>", text, re.DOTALL)
        clean = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
        thinking = "\n".join(b.strip() for b in think_blocks)
        return thinking, clean

    # ─── Non-streaming chat (used by gateway / tests) ────────────────────────

    async def chat(self, user_message: str, conversation_id: str | None = None) -> dict:
        """
        Process a user message through the full agentic ReAct loop.
        Returns the final consolidated response dict.
        """
        conv_id = conversation_id
        if self.memory:
            if not conv_id:
                conv_id = await self.memory.create_conversation()
            await self.memory.add_message(conv_id, "user", user_message)

        context_messages = await self._build_context(conv_id, user_message)
        rag_extra = await self._rag_context(user_message, conv_id)
        system = self._build_system(rag_extra)

        tools_list = list(self.tools.values()) if self.tools else None
        final_resp: ModelResponse | None = None
        tool_errors: list[str] = []

        for turn in range(self.MAX_TURNS):
            resp: ModelResponse = await self.model.chat(
                context_messages, system=system, tools=tools_list
            )
            final_resp = resp

            if not resp.tool_calls:
                # Self-correction: if last turn had errors, try one more time with error context
                if tool_errors and self.MAX_RETRIES > 0:
                    error_ctx = "Previous tool calls produced errors:\n" + "\n".join(tool_errors[-3:])
                    error_ctx += "\nPlease diagnose and fix the issue."
                    context_messages.append({"role": "user", "content": error_ctx})
                    tool_errors = []
                    continue
                break

            # Append assistant message with tool_calls
            assistant_msg = _make_assistant_msg(resp)
            context_messages.append(assistant_msg)

            # Execute tools
            for tc in resp.tool_calls:
                result_str = await self._execute_tool(tc)
                if "[ERROR]" in result_str:
                    tool_errors.append(f"Tool '{tc.name}': {result_str[:200]}")
                context_messages.append(_make_tool_msg(tc, result_str))

        final_content = final_resp.content if final_resp else ""
        _, clean_content = self._extract_thinking(final_content)

        if self.memory and conv_id and final_resp:
            await self.memory.add_message(
                conv_id, "assistant", clean_content,
                tokens=final_resp.output_tokens,
                metadata={"model": final_resp.model, "provider": final_resp.provider},
            )
            await self._auto_title(conv_id, user_message)

        return {
            "conversation_id": conv_id or "",
            "response": clean_content,
            "model": f"{final_resp.provider}/{final_resp.model}" if final_resp else "unknown",
            "input_tokens": final_resp.input_tokens if final_resp else 0,
            "output_tokens": final_resp.output_tokens if final_resp else 0,
            "latency_ms": round(final_resp.latency_ms, 1) if final_resp else 0,
            "cost_usd": final_resp.cost_usd if final_resp else 0,
        }

    # ─── Streaming chat (used by CLI) ────────────────────────────────────────

    async def chat_stream(
        self, user_message: str, conversation_id: str | None = None
    ) -> AsyncGenerator[dict, None]:
        """
        Stream the full agentic ReAct loop token-by-token.
        Yields typed event dicts for the CLI to render.

        Event types:
          { type: "thinking",  content: str }   ← agent's <think> reasoning
          { type: "token",     content: str }   ← response tokens
          { type: "tool_use",  name: str, args: dict }
          { type: "tool_result", name: str, content: str, is_error: bool }
          { type: "done",      content: str, conversation_id: str, ... }
        """
        conv_id = conversation_id
        if self.memory:
            if not conv_id:
                conv_id = await self.memory.create_conversation()
            await self.memory.add_message(conv_id, "user", user_message)

        context_messages = await self._build_context(conv_id, user_message)
        rag_extra = await self._rag_context(user_message, conv_id)
        system = self._build_system(rag_extra)

        tools_list = list(self.tools.values()) if self.tools else None
        full_response = ""
        start = time.monotonic()
        tool_errors: list[str] = []
        retry_count = 0

        for turn in range(self.MAX_TURNS):
            has_tool_call = False
            tool_calls_this_turn: list[ToolCall] = []
            turn_content = ""
            think_buf = ""
            in_think = False

            # Stream this turn
            async for chunk_or_tool in self.model.chat_stream(
                context_messages, system=system, tools=tools_list
            ):
                if isinstance(chunk_or_tool, ToolCall):
                    has_tool_call = True
                    tool_calls_this_turn.append(chunk_or_tool)
                    yield {
                        "type": "tool_use",
                        "name": chunk_or_tool.name,
                        "args": chunk_or_tool.arguments,
                        "conversation_id": conv_id or "",
                    }
                else:
                    tok = chunk_or_tool
                    turn_content += tok

                    # Parse <think> tags on the fly
                    think_buf += tok
                    if "<think>" in think_buf and not in_think:
                        in_think = True
                        # yield everything before the tag as normal tokens
                        pre, think_buf = think_buf.split("<think>", 1)
                        if pre:
                            full_response += pre
                            yield {"type": "token", "content": pre, "conversation_id": conv_id or ""}
                        continue

                    if in_think:
                        if "</think>" in think_buf:
                            thought, think_buf = think_buf.split("</think>", 1)
                            in_think = False
                            if self.SHOW_THINKING:
                                yield {"type": "thinking", "content": thought.strip(), "conversation_id": conv_id or ""}
                            # yield remainder after </think>
                            if think_buf:
                                full_response += think_buf
                                yield {"type": "token", "content": think_buf, "conversation_id": conv_id or ""}
                                think_buf = ""
                        # still accumulating think block
                        continue

                    full_response += tok
                    yield {"type": "token", "content": tok, "conversation_id": conv_id or ""}

            # Flush any remaining think_buf (no closing tag)
            if think_buf:
                full_response += think_buf
                yield {"type": "token", "content": think_buf, "conversation_id": conv_id or ""}

            if not has_tool_call:
                # Self-correction: retry if tools produced errors
                if tool_errors and retry_count < self.MAX_RETRIES:
                    retry_count += 1
                    error_summary = "\n".join(tool_errors[-3:])
                    correction_msg = (
                        f"<think>The previous tool calls produced errors. I need to self-correct.</think>\n"
                        f"I encountered errors:\n{error_summary}\n"
                        f"Let me diagnose and retry..."
                    )
                    context_messages.append({"role": "user", "content": error_summary})
                    tool_errors = []
                    yield {"type": "thinking", "content": f"Self-correcting (attempt {retry_count})...", "conversation_id": conv_id or ""}
                    continue
                break

            # Append assistant turn with tool_calls
            context_messages.append(_make_assistant_msg_from_stream(turn_content, tool_calls_this_turn))

            # Execute tools
            for tc in tool_calls_this_turn:
                result_str = await self._execute_tool(tc)
                is_error = "[ERROR]" in result_str
                if is_error:
                    tool_errors.append(f"Tool '{tc.name}': {result_str[:300]}")

                yield {
                    "type": "tool_result",
                    "name": tc.name,
                    "content": result_str,
                    "is_error": is_error,
                    "conversation_id": conv_id or "",
                }
                context_messages.append(_make_tool_msg(tc, result_str))

        latency = (time.monotonic() - start) * 1000
        _, clean = self._extract_thinking(full_response)

        if self.memory and conv_id:
            await self.memory.add_message(conv_id, "assistant", clean)
            await self._auto_title(conv_id, user_message)

        yield {
            "type": "done",
            "content": clean,
            "conversation_id": conv_id or "",
            "model": f"{self.model.provider}/{self.model.model}",
            "latency_ms": round(latency, 1),
        }

    # ─── Autonomous run (fire-and-forget goal execution) ────────────────────

    async def run_goal(
        self, goal: str, conversation_id: str | None = None
    ) -> AsyncGenerator[dict, None]:
        """
        Execute a long-horizon goal autonomously.
        The agent first plans (via plan_goal tool), then executes steps in order.
        Yields progress events suitable for CLI display.
        """
        # Inject a planning directive into the message
        planning_prompt = (
            f"Your goal: {goal}\n\n"
            "Step 1: Call plan_goal to break this into ordered sub-tasks.\n"
            "Step 2: Execute each sub-task using the available tools.\n"
            "Step 3: After completing each step, call complete_step to mark it done.\n"
            "Step 4: Do NOT stop until all steps are done and the goal is fully achieved.\n"
            "Begin now."
        )
        async for event in self.chat_stream(planning_prompt, conversation_id):
            yield event

    # ─── Helpers ────────────────────────────────────────────────────────────

    async def _build_context(self, conv_id: str | None, user_message: str) -> list[dict]:
        if self.memory and conv_id:
            return await self.memory.get_context_messages(conv_id)
        return [{"role": "user", "content": user_message}]

    async def _rag_context(self, user_message: str, conv_id: str | None) -> str:
        if not (self.memory and self.config.memory.rag_enabled):
            return ""
        results = await self.memory.search(user_message, limit=3)
        snippets = [
            f"[Past memory] {r['role']}: {r['content'][:200]}"
            for r in results
            if r.get("conversation_id") != conv_id
        ]
        return ("\n--- Relevant memories ---\n" + "\n".join(snippets)) if snippets else ""

    async def _execute_tool(self, tc: ToolCall) -> str:
        tool = self.tools.get(tc.name)
        if not tool:
            return f"[ERROR] Tool '{tc.name}' not found. Available: {list(self.tools.keys())}"
        log.info(f"[magenta]⚙ Agent tool:[/] [bold]{tc.name}[/]({tc.arguments})")
        try:
            result = await tool.execute(**tc.arguments)
            return str(result)
        except Exception as e:
            return f"[ERROR] Tool '{tc.name}' raised exception: {e}"

    async def _auto_title(self, conv_id: str, user_message: str):
        if not self.memory:
            return
        title = await self.memory.get_conversation_title(conv_id)
        if not title or title in ("", "New Chat"):
            short = user_message[:60].strip()
            if len(user_message) > 60:
                short += "..."
            await self.memory.update_conversation_title(conv_id, short)


# ─── Message builders ─────────────────────────────────────────────────────────

def _make_assistant_msg(resp: ModelResponse) -> dict:
    msg: dict = {"role": "assistant", "content": resp.content or ""}
    if resp.tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
            }
            for tc in resp.tool_calls
        ]
    return msg


def _make_assistant_msg_from_stream(content: str, tool_calls: list[ToolCall]) -> dict:
    msg: dict = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
            }
            for tc in tool_calls
        ]
    return msg


def _make_tool_msg(tc: ToolCall, result: str) -> dict:
    return {
        "role": "tool",
        "tool_call_id": tc.id,
        "name": tc.name,
        "content": result,
    }
