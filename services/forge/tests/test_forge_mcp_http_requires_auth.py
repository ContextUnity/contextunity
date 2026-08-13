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
    allowed, reason = mcp_auth.check_mcp_tool_access(None, "get_doc_job_status")
    assert allowed is False
    assert "Authentication required" in reason


def test_admin_read_allows_read_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", "get_doc_job_status")
    assert allowed is True, reason


@pytest.mark.parametrize(
    "tool_name",
    ["enqueue_doc_refresh", "enqueue_doc_delete", "enqueue_doc_rename"],
)
def test_admin_read_denied_for_write_tool(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool_name)
    assert allowed is False
    assert tool_name in reason


@pytest.mark.parametrize(
    "tool_name",
    ["enqueue_doc_refresh", "enqueue_doc_delete", "enqueue_doc_rename"],
)
def test_admin_write_token_allows_write_tool(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )
    allowed, reason = mcp_auth.check_mcp_tool_access("bearer", tool_name)
    assert allowed is True, reason


def test_admin_all_satisfies_read_and_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: admin:all must pass via has_permission, not raw membership."""
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_ALL))
    assert mcp_auth.check_mcp_tool_access("bearer", "get_doc_job_status")[0] is True
    assert mcp_auth.check_mcp_tool_access("bearer", "enqueue_doc_refresh")[0] is True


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


def test_local_insecure_loopback_does_not_duplicate_client_auth_middleware(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Transport construction owns auth; repeated run calls do not mutate middleware."""
    monkeypatch.setenv("CU_FORGE_MCP_BEARER", "cli-owned-token")
    monkeypatch.setenv("FORGE_MCP_INSECURE", "1")
    installed: list[object] = []
    monkeypatch.setattr(mcp_server.mcp, "add_middleware", installed.append)
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *_a, **_k: None)

    mcp_server.run("http", host="127.0.0.1")

    assert installed == []
    assert [type(item).__name__ for item in mcp_server.mcp.middleware].count(
        "ForgeMcpAuthMiddleware"
    ) == 1


def test_unknown_transport_is_rejected_before_server_run(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: dict[str, bool] = {}
    monkeypatch.setattr(
        mcp_server.local_mcp, "run", lambda *_args, **_kwargs: ran.setdefault("ran", True)
    )

    with pytest.raises(ValueError, match="Unsupported MCP transport"):
        mcp_server.run("websocket")

    assert "ran" not in ran


def test_public_run_rejects_stdio_before_local_server_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_server.local_mcp,
        "run",
        lambda *_args, **_kwargs: pytest.fail("public run must not start stdio"),
    )

    with pytest.raises(RuntimeError, match="contextunity local mcp"):
        mcp_server.run("stdio")
