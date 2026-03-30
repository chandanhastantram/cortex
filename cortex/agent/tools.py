"""
Cortex Agent Tools
---
Definitions for tools that the agent can autonomously call.
"""
from __future__ import annotations

import json
from typing import Callable, Any, Awaitable


class Tool:
    """A tool that can be used by the agent."""

    def __init__(self, name: str, description: str, parameters: dict, func: Callable[..., Awaitable[Any] | Any]):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.func = func

    def to_openai(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            }
        }

    def to_anthropic(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }

    async def execute(self, **kwargs) -> str:
        """Execute the tool function."""
        try:
            import inspect
            if inspect.iscoroutinefunction(self.func):
                result = await self.func(**kwargs)
            else:
                result = self.func(**kwargs)
            
            if isinstance(result, str):
                return result
            return json.dumps(result)
        except Exception as e:
            return f"Error executing tool {self.name}: {str(e)}"
