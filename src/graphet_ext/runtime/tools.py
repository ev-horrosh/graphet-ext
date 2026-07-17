"""Named tool registry for workflow steps / agents (Tier B)."""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolSpec:
    """One registered tool."""

    name: str
    description: str
    fn: Callable[..., Any]


@dataclass
class ToolRegistry:
    """Register and call named tools (sync or async)."""

    _tools: dict[str, ToolSpec] = field(default_factory=dict)

    def register(
        self,
        name: str,
        fn: Callable[..., Any],
        *,
        description: str = "",
    ) -> None:
        name = name.strip()
        if not name:
            raise ValueError("tool name is required")
        self._tools[name] = ToolSpec(name=name, description=description or name, fn=fn)

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"unknown tool: {name!r}") from exc

    def names(self) -> list[str]:
        return sorted(self._tools)

    def list(self) -> list[ToolSpec]:
        return [self._tools[n] for n in self.names()]

    async def call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        spec = self.get(name)
        result = spec.fn(*args, **kwargs)
        if inspect.isawaitable(result):
            return await result
        return result


def echo_tool(text: str) -> str:
    """Example tool: echo input (tests / demos)."""
    return str(text)


def add_numbers(a: float, b: float) -> float:
    """Example tool: add two numbers."""
    return float(a) + float(b)


def default_demo_registry() -> ToolRegistry:
    """Registry with echo + add_numbers for demos."""
    reg = ToolRegistry()
    reg.register("echo", echo_tool, description="Echo a string")
    reg.register("add_numbers", add_numbers, description="Add two numbers")
    return reg
