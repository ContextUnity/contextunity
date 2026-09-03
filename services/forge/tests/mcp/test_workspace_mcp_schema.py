"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

from typing import Literal

import pytest

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_worktree_mcp_registration_rejects_malformed_fields_before_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import FastMCP
    from fastmcp.exceptions import ValidationError

    from contextunity.forge.lab.mcp.tools import workspace as tools
    from contextunity.forge.workspace.worktree_contracts import WorktreeResponse

    def reject_service_call(
        action: Literal["list", "init", "purge", "diff"],
        path: str | None = None,
        workspace_id: str | None = None,
        other_workspace_id: str | None = None,
        limit: int | None = None,
    ) -> WorktreeResponse:
        del action, path, workspace_id, other_workspace_id, limit
        pytest.fail("malformed workspace request reached the service")

    monkeypatch.setattr(tools.workspace_service, "worktree", reject_service_call)
    mcp = FastMCP("worktree-schema")
    tools.register(mcp)
    worktree_tool = next(tool for tool in await mcp.list_tools() if tool.name == "worktree")
    properties = worktree_tool.parameters["properties"]
    constrained = {
        name: next(item for item in properties[name]["anyOf"] if item.get("type") != "null")
        for name in ("path", "workspace_id", "other_workspace_id", "limit")
    }

    assert constrained["path"]["minLength"] == 1
    assert constrained["path"]["maxLength"] == 2048
    assert constrained["workspace_id"]["pattern"] == "^[0-9a-f]{24}$"
    assert constrained["other_workspace_id"]["pattern"] == "^[0-9a-f]{24}$"
    assert constrained["limit"]["minimum"] == 1
    assert constrained["limit"]["maximum"] == 100
    for malformed in (
        {"action": "list", "path": ""},
        {"action": "list", "workspace_id": "not-an-id"},
        {"action": "diff", "workspace_id": "0" * 24, "other_workspace_id": "1" * 24, "limit": 101},
    ):
        with pytest.raises(ValidationError):
            await mcp.call_tool("worktree", malformed)
