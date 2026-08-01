"""Closed HTTP permission policy for the active Forge MCP tool surface."""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.mcp import server as mcp_server
from contextunity.forge.mcp.server import _create_mcp

READ_TOOLS = {"search_docs", "get_doc", "get_doc_job_status"}
WRITE_TOOLS = {"enqueue_doc_refresh", "enqueue_doc_delete", "enqueue_doc_rename"}
EDGE_READ_TOOLS = {"traverse_cell_graph"}


def _tok(*permissions: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=tuple(permissions))


def test_http_permission_registry_exactly_matches_active_remote_tools() -> None:
    assert mcp_auth.HTTP_TOOL_PERMISSIONS == {
        **{name: Permissions.ADMIN_READ for name in READ_TOOLS},
        **{name: Permissions.ADMIN_WRITE for name in WRITE_TOOLS},
        **{name: Permissions.BRAIN_READ for name in EDGE_READ_TOOLS},
    }


def test_rendered_remote_tool_permissions_match_registry() -> None:
    instructions = _create_mcp(include_workspace_tools=False).instructions or ""
    rendered: dict[str, str] = {}
    for line in instructions.splitlines():
        if not line.startswith("- `") or "; requires `" not in line:
            continue
        tool_name = line.split("`", 2)[1]
        permission = line.rsplit("`", 2)[1]
        rendered[tool_name] = permission

    assert rendered == dict(mcp_auth.HTTP_TOOL_PERMISSIONS)


def test_server_transport_doc_names_tool_specific_permission_owner() -> None:
    assert "HTTP_TOOL_PERMISSIONS" in (mcp_server.__doc__ or "")
    assert "admin:read" not in (mcp_server.__doc__ or "")


def test_read_token_is_limited_to_declared_read_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))

    for tool in sorted(READ_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is True, reason
    for tool in sorted(WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is False
        assert tool in reason
    for tool in sorted(EDGE_READ_TOOLS):
        allowed, _ = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is False


def test_write_token_allows_declared_write_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )

    for tool in sorted(WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is True, reason


def test_cell_edge_traversal_requires_brain_read_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.BRAIN_READ),
    )
    assert mcp_auth.check_mcp_tool_access("bearer", "traverse_cell_graph")[0] is True

    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ),
    )
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "traverse_cell_graph")
    assert allowed is False
    assert "brain:read" in reason


def test_unknown_tool_and_missing_bearer_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_ALL))
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "future_tool")
    assert allowed is False
    assert "not authorized" in reason

    monkeypatch.undo()
    allowed, reason = mcp_auth.check_mcp_tool_access(None, "search_docs")
    assert allowed is False
    assert "Authentication required" in reason


def test_missing_bearer_names_the_tool_specific_permission() -> None:
    allowed, reason = mcp_auth.check_mcp_tool_access(None, "traverse_cell_graph")

    assert allowed is False
    assert Permissions.BRAIN_READ in reason
    assert Permissions.ADMIN_READ not in reason
