"""WS-7.4 — subprocess/action tools are stdio-only over the wire.

``run_ruff`` / ``run_tests`` / ``refresh_docs`` / ``cleanup_stale`` are action
tools that must NOT be invocable over HTTP with a read-only token; a caller
needs ``admin:write`` (or must use the stdio transport, which trusts the OS
user). Read tools remain callable with ``admin:read``.
"""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth import mcp as mcp_auth


def _tok(*perms: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=tuple(perms))


def test_action_tools_denied_for_read_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    for tool in sorted(mcp_auth.HTTP_WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is False, f"{tool} must be denied for an admin:read-only token"
        assert tool in reason


def test_read_tools_allowed_for_read_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    for tool in ("search_docs", "get_doc", "list_docs", "doc_stats"):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is True, reason


def test_action_tools_allowed_with_write_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )
    for tool in sorted(mcp_auth.HTTP_WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool)
        assert allowed is True, reason


def test_action_tools_denied_without_any_bearer() -> None:
    for tool in sorted(mcp_auth.HTTP_WRITE_TOOLS):
        allowed, reason = mcp_auth.check_mcp_tool_access(None, tool)
        assert allowed is False
        assert "Authentication required" in reason
