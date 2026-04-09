"""
MCP Tool modules — BiDi registry for Stream Executor.

Tools are registered in two places:
1. FastMCP server (server.py) — for stdio/SSE MCP clients (Cursor, Claude Desktop)
2. BiDi registry (this file) — for Router's ToolExecutorStream

The registry maps tool_name → async callable so that the Stream Executor
can dispatch tool calls without spinning up a full FastMCP server.
"""

from __future__ import annotations


class _ToolRegistry:
    """Lazy tool registry — tools are loaded on first access to avoid Django import issues."""

    def __init__(self):
        self._tools: dict | None = None

    @property
    def tools(self) -> dict:
        if self._tools is None:
            self._tools = _build_tool_map()
        return self._tools


def _build_tool_map() -> dict:
    """Build the mapping of tool_name → async function.

    We use a lightweight FastMCP instance purely as a decorator collector.
    The MCP server is never started — we just extract the registered callables.
    """
    import asyncio

    from fastmcp import FastMCP

    tmp = FastMCP("_registry_collector")

    from . import enrichment, gardener, harvester, matching, products, suppliers

    matching.register(tmp)
    suppliers.register(tmp)
    products.register(tmp)
    enrichment.register(tmp)
    harvester.register(tmp)
    gardener.register(tmp)

    # FastMCP v3+: use public list_tools() API
    # Each FunctionTool has a .fn attribute pointing to the original async function
    async def _collect():
        tool_map = {}
        for tool in await tmp.list_tools():
            tool_map[tool.name] = tool.fn
        return tool_map

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(lambda: asyncio.run(_collect())).result()
    return asyncio.run(_collect())


registry = _ToolRegistry()

__all__ = ["registry"]
