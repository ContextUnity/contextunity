"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import pytest
from fastmcp.exceptions import ToolError

pytest_plugins = ("support.workspace_mcp_fixtures",)

_IRRELEVANT_VALUE = "ignored"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "arguments"),
    [
        ("doctor", {"selector": _IRRELEVANT_VALUE}),
        ("doctor", {"depth": 2}),
        ("doctor", {"with_rationale": False}),
        ("doctor", {"profile": "runtime"}),
        ("unwired", {"direction": "out"}),
        ("query", {"selector": "example", "direction": "out"}),
        ("slice", {"selector": "file:packages/core/example.py", "view": "full"}),
        ("path", {"selector": "a", "selector_to": "b", "direction": "in"}),
        ("neighbors", {"selector": "a", "view": "paths-only"}),
        ("impact", {"selector": "a", "direction": "out"}),
        ("analyze", {"selector": _IRRELEVANT_VALUE, "analysis_sql": "SELECT id FROM nodes"}),
        ("overview", {"query_text": _IRRELEVANT_VALUE}),
        ("overview", {"cursor": _IRRELEVANT_VALUE}),
    ],
)
async def test_code_map_query_rejects_irrelevant_parameters(
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    arguments: dict[str, object],
) -> None:
    from contextunity.forge.mcp import server

    with pytest.raises(ToolError, match="only valid|does not accept|not valid"):
        await server.create_local_mcp().call_tool(
            "code_map_query",
            {"operation": operation, "refresh": "never", **arguments},
        )
