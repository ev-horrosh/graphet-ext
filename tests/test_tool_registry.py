"""Tool registry."""

from __future__ import annotations

import pytest

from graphet_ext.runtime.tools import ToolRegistry, default_demo_registry


@pytest.mark.asyncio
async def test_register_call_sync_async() -> None:
    reg = ToolRegistry()
    reg.register("echo", lambda s: f"E:{s}", description="echo")

    async def mul(a, b):
        return a * b

    reg.register("mul", mul, description="mul")
    assert await reg.call("echo", "hi") == "E:hi"
    assert await reg.call("mul", 3, 4) == 12
    assert "echo" in reg.names()


@pytest.mark.asyncio
async def test_missing() -> None:
    reg = ToolRegistry()
    with pytest.raises(KeyError):
        await reg.call("nope")


@pytest.mark.asyncio
async def test_demo_registry() -> None:
    reg = default_demo_registry()
    assert await reg.call("echo", "x") == "x"
    assert await reg.call("add_numbers", 1, 2) == 3.0
