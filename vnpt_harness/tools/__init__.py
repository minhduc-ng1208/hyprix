"""Tool registry and safe JSON argument dispatcher."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

ToolHandler = Callable[..., Awaitable[str | list[dict[str, Any]]]]


@dataclass
class _RegisteredTool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler


class ToolRegistry:
    """Stores OpenAI-format tool definitions and safely dispatches model tool calls."""

    def __init__(self) -> None:
        self._tools: dict[str, _RegisteredTool] = {}

    def register(
        self,
        *,
        name: str,
        description: str,
        parameters: dict[str, Any],
        handler: ToolHandler,
    ) -> None:
        self._tools[name] = _RegisteredTool(
            name=name,
            description=description,
            parameters=parameters,
            handler=handler,
        )

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in self._tools.values()
        ]

    async def dispatch(self, name: str, raw_arguments: str) -> str | list[dict[str, Any]]:
        tool = self._tools.get(name)
        if tool is None:
            return f"Error: unknown tool '{name}'."

        try:
            args = json.loads(raw_arguments) if raw_arguments else {}
        except json.JSONDecodeError as exc:
            return f"Error: invalid JSON arguments for '{name}': {exc}"

        if not isinstance(args, dict):
            return f"Error: arguments for '{name}' must be a JSON object."

        required = tool.parameters.get("required") or []
        missing = [k for k in required if k not in args]
        if missing:
            return f"Error: missing required argument(s) for '{name}': {', '.join(missing)}"

        allowed = set((tool.parameters.get("properties") or {}).keys())
        unexpected = [k for k in args.keys() if allowed and k not in allowed]
        if unexpected:
            return f"Error: unexpected argument(s) for '{name}': {', '.join(unexpected)}"

        try:
            return await tool.handler(**args)
        except Exception as exc:
            return f"Error executing '{name}': {type(exc).__name__}: {exc}"
