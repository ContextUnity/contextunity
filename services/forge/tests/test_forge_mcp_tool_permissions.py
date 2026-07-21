"""Closed HTTP permission policy for the active Forge MCP tool surface."""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth import mcp as mcp_auth

READ_TOOLS = {"search_docs", "get_doc", "get_doc_job_status"}
WRITE_TOOLS = {"enqueue_doc_refresh", "enqueue_doc_delete", "enqueue_doc_rename"}


def _tok(*permissions: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=tuple(permissions))


def test_http_permission_registry_exactly_matches_active_remote_tools() -> None:
    assert mcp_auth.HTTP_TOOL_PERMISSIONS == {
        **{name: Permissions.ADMIN_READ for name in READ_TOOLS},
        **{name: Permissions.ADMIN_WRITE for name in WRITE_TOOLS},
    }


def test_read_token_is_limited_to_declared_read_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))

    for tool in sorted(READ_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is True, reason
    for tool in sorted(WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is False
        assert tool in reason


def test_write_token_allows_declared_write_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )

    for tool in sorted(WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is True, reason


def test_unknown_tool_and_missing_bearer_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_ALL))
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "future_tool")
    assert allowed is False
    assert "not authorized" in reason

    monkeypatch.undo()
    allowed, reason = mcp_auth.check_mcp_tool_access(None, "search_docs")
    assert allowed is False
    assert "Authentication required" in reason
