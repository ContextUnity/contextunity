"""Public FastMCP Code Map currentness contracts."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.forge.workspace.contracts import CodeMapStaleResult

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_missing_code_map_is_exposed_as_structured_mcp_read_result(
    workspace: Path,
) -> None:
    from fastmcp import Client

    from contextunity.forge.mcp import server

    (workspace / "packages").mkdir()
    async with Client(server.create_local_mcp()) as client:
        result = await client.call_tool(
            "code_map_query",
            {"operation": "doctor", "refresh": "never"},
        )

    assert result.structured_content is not None
    payload = result.structured_content["result"]
    assert isinstance(payload, dict)
    response = CodeMapStaleResult.model_validate(payload)

    assert response.index_state == "missing"
    assert response.result_available is False
    assert response.operation == "doctor"
    assert response.result == {
        "status": "stale",
        "database_state": "missing",
        "refresh_required": True,
    }
