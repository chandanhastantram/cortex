"""
Cortex Agent Runtime
---
The core reasoning loop that ties models, memory, and tools together.
"""
from __future__ import annotations

import time
from typing import AsyncGenerator

from cortex.config import CortexConfig
from cortex.agent.models import ModelAdapter, ModelResponse, ToolCall
from cortex.agent.memory import Memory
from cortex.agent.tools import Tool
from cortex.utils.logger import log


class AgentRuntime:
    """The Cortex agent — orchestrates model calls, memory, and tools."""

    def __init__(self, config: CortexConfig):
        self.config = config
        self.persona = config.persona

        # Model adapter
        self.model = ModelAdapter(
            provider=config.model.provider,
            model=config.model.model,
            api_key=config.model.api_key,
            base_url=config.model.base_url,
            temperature=config.model.temperature,
            max_tokens=config.model.max_tokens,
            fallback_models=config.model.fallback_models,
        )

        # Memory
        self.memory = Memory(
            db_path=config.memory.db_path,
            max_context=config.memory.max_context_messages,
            rag_top_k=config.memory.rag_top_k,
        ) if config.memory.enabled else None

        self.tools: dict[str, Tool] = {}
        self._started = False

    def register_tool(self, tool: Tool):
        self.tools[tool.name] = tool

    async def start(self):
        """Initialize the agent runtime."""
        if self.memory:
            await self.memory.init()
        self._started = True
        log.info("[bold green]Agent runtime started[/] 🧠")

    async def stop(self):
        if self.memory:
            await self.memory.close()
        self._started = False

    async def chat(self, user_message: str, conversation_id: str | None = None) -> dict:
        """
        Process a user message and return the assistant response.
        Returns: { conversation_id, response, tokens, latency_ms, model }
        """
        # Ensure or create conversation
        conv_id = conversation_id
        if self.memory:
            if not conv_id:
                conv_id = await self.memory.create_conversation()
            await self.memory.add_message(conv_id, "user", user_message)

        # Build context
        context_messages = []
        if self.memory and conv_id:
            context_messages = await self.memory.get_context_messages(conv_id)
        else:
            context_messages = [{"role": "user", "content": user_message}]

        # RAG: search memory for relevant context
        rag_context = ""
        if self.memory and self.config.memory.rag_enabled:
            results = await self.memory.search(user_message, limit=3)
            if results:
                snippets = []
                for r in results:
                    if r["conversation_id"] != conv_id:
                        snippets.append(f"[Past memory] {r['role']}: {r['content'][:200]}")
                if snippets:
                    rag_context = "\n\n--- Relevant memories ---\n" + "\n".join(snippets)

        # Build system prompt
        system = self.persona
        if rag_context:
            system += rag_context

        # ReAct Loop
        tools_list = list(self.tools.values()) if self.tools else None
        max_turns = 5
        final_resp: ModelResponse | None = None

        for turn in range(max_turns):
            resp: ModelResponse = await self.model.chat(context_messages, system=system, tools=tools_list)
            final_resp = resp

            if not resp.tool_calls:
                break
                
            # Execute tool calls
            for tc in resp.tool_calls:
                tool = self.tools.get(tc.name)
                if not tool:
                    result_str = f"Error: Tool {tc.name} not found."
                else:
                    log.info(f"[magenta]Agent using tool:[/] {tc.name}({tc.arguments})")
                    result_str = await tool.execute(**tc.arguments)

                # Append to context as an observation
                obs = f"Observation from {tc.name}: {result_str}"
                context_messages.append({"role": "user", "content": obs})
                # Add a system instruction to continue
                context_messages.append({"role": "system", "content": "Tool executed. Please provide the final response or call another tool."})
        
        # Store response
        if self.memory and conv_id and final_resp:
            await self.memory.add_message(
                conv_id, "assistant", resp.content,
                tokens=resp.output_tokens,
                metadata={"model": resp.model, "provider": resp.provider},
            )
            # Auto-title on first exchange
            title = await self.memory.get_conversation_title(conv_id)
            if not title or title == "New Chat" or title == "":
                short_title = user_message[:60].strip()
                if len(user_message) > 60:
                    short_title += "..."
                await self.memory.update_conversation_title(conv_id, short_title)

        return {
            "conversation_id": conv_id or "",
            "response": final_resp.content if final_resp else "",
            "model": f"{final_resp.provider}/{final_resp.model}" if final_resp else "unknown",
            "input_tokens": final_resp.input_tokens if final_resp else 0,
            "output_tokens": final_resp.output_tokens if final_resp else 0,
            "latency_ms": round(final_resp.latency_ms, 1) if final_resp else 0,
            "cost_usd": final_resp.cost_usd if final_resp else 0,
        }

    async def chat_stream(self, user_message: str,
                          conversation_id: str | None = None) -> AsyncGenerator[dict, None]:
        """
        Stream a response token by token.
        Yields: { type: "token" | "done", content, conversation_id, ... }
        """
        conv_id = conversation_id
        if self.memory:
            if not conv_id:
                conv_id = await self.memory.create_conversation()
            await self.memory.add_message(conv_id, "user", user_message)

        # Build context
        context_messages = []
        if self.memory and conv_id:
            context_messages = await self.memory.get_context_messages(conv_id)
        else:
            context_messages = [{"role": "user", "content": user_message}]

        system = self.persona
        if self.memory and self.config.memory.rag_enabled:
            results = await self.memory.search(user_message, limit=3)
            if results:
                snippets = [f"[Past memory] {r['role']}: {r['content'][:200]}" for r in results if r["conversation_id"] != conv_id]
                if snippets:
                    system += "\n\n--- Relevant memories ---\n" + "\n".join(snippets)

        tools_list = list(self.tools.values()) if self.tools else None
        max_turns = 5
        full_response = ""
        start = time.monotonic()

        for turn in range(max_turns):
            has_tool_call = False
            async for chunk_or_tool in self.model.chat_stream(context_messages, system=system, tools=tools_list):
                if isinstance(chunk_or_tool, ToolCall):
                    has_tool_call = True
                    tc = chunk_or_tool
                    yield {"type": "tool_use", "name": tc.name, "conversation_id": conv_id or ""}
                    
                    tool = self.tools.get(tc.name)
                    if not tool:
                        result_str = f"Error: Tool {tc.name} not found."
                    else:
                        log.info(f"[magenta]Agent using tool (stream):[/] {tc.name}({tc.arguments})")
                        result_str = await tool.execute(**tc.arguments)
                    
                    obs = f"Observation from {tc.name}: {result_str}"
                    context_messages.append({"role": "user", "content": obs})
                    context_messages.append({"role": "system", "content": "Tool executed. Please provide the final response or call another tool."})
                else:
                    full_response += chunk_or_tool
                    yield {"type": "token", "content": chunk_or_tool, "conversation_id": conv_id or ""}
            
            if not has_tool_call:
                break

        latency = (time.monotonic() - start) * 1000

        # Store full response
        if self.memory and conv_id:
            await self.memory.add_message(conv_id, "assistant", full_response)
            title = await self.memory.get_conversation_title(conv_id)
            if not title or title == "New Chat" or title == "":
                short_title = user_message[:60].strip()
                if len(user_message) > 60:
                    short_title += "..."
                await self.memory.update_conversation_title(conv_id, short_title)

        yield {
            "type": "done",
            "content": full_response,
            "conversation_id": conv_id or "",
            "model": f"{self.model.provider}/{self.model.model}",
            "latency_ms": round(latency, 1),
        }
