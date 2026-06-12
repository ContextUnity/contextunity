"""WS-7.4 — MCP HTTP transport auth gate + fail-closed startup.

Covers:
- ``check_mcp_tool_access`` denies calls without a valid bearer.
- The permission hierarchy is honoured via ``has_permission`` (regression for
  the raw-membership bug: an ``admin:all`` token must satisfy both
  ``admin:read`` and ``admin:write``).
- ``run()`` fails closed for http/sse transport when no auth is configured and
  refuses to bind a non-loopback host without the insecure flag.
"""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.mcp import server as mcp_server


def _tok(*perms: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=tuple(perms))


# ── Bearer gate (check_mcp_tool_access) ─────────────────────────────────────


def test_missing_bearer_is_denied() -> None:
    allowed, reason = mcp_auth.check_mcp_tool_access(None, "search_docs")
    assert allowed is False
    assert "Authentication required" in reason


def test_admin_read_allows_read_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "search_docs")
    assert allowed is True, reason


def test_admin_read_denied_for_write_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "run_tests")
    assert allowed is False
    assert "run_tests" in reason


def test_admin_write_token_allows_write_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "run_tests")
    assert allowed is True, reason


def test_admin_all_satisfies_read_and_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: admin:all must pass via has_permission, not raw membership."""
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_ALL))
    assert mcp_auth.check_mcp_tool_access("bearer", "search_docs")[0] is True
    assert mcp_auth.check_mcp_tool_access("bearer", "run_tests")[0] is True


# ── run() startup hardening ─────────────────────────────────────────────────


def test_http_without_bearer_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_FORGE_MCP_BEARER", raising=False)
    monkeypatch.delenv("FORGE_MCP_INSECURE", raising=False)
    monkeypatch.delenv("FASTMCP_HOST", raising=False)
    ran: dict[str, bool] = {}
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *a, **k: ran.setdefault("ran", True))
    with pytest.raises(RuntimeError, match="CU_FORGE_MCP_BEARER"):
        mcp_server.run("http")
    assert "ran" not in ran


def test_http_refuses_non_loopback_without_insecure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", "secret")
    monkeypatch.delenv("FORGE_MCP_INSECURE", raising=False)
    ran: dict[str, bool] = {}
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *a, **k: ran.setdefault("ran", True))
    with pytest.raises(RuntimeError, match="non-loopback"):
        mcp_server.run("http", host="0.0.0.0")
    assert "ran" not in ran


def test_http_insecure_flag_allows_non_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_FORGE_MCP_BEARER", raising=False)
    monkeypatch.setenv("FORGE_MCP_INSECURE", "1")
    captured: dict[str, object] = {}

    def fake_run(transport: str, **kwargs: object) -> None:
        captured["transport"] = transport
        captured["host"] = kwargs.get("host")

    monkeypatch.setattr(mcp_server.mcp, "run", fake_run)
    mcp_server.run("http", host="0.0.0.0")
    assert captured["transport"] == "http"
    assert captured["host"] == "0.0.0.0"


def test_stdio_needs_no_auth_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_FORGE_MCP_BEARER", raising=False)
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        mcp_server.mcp, "run", lambda *a, **k: captured.update(args=a, kwargs=k)
    )
    mcp_server.run("stdio")
    assert captured["args"] == ("stdio",)
