"""WS-7 — ForgeMcpAuthMiddleware enforces the auth gate on live tool calls.

The gate function ``check_mcp_tool_access`` was previously never wired into the
running server (only unit-tested in isolation). These tests exercise the actual
``on_call_tool`` middleware hook to prove that:

- over HTTP, a tool call without a valid bearer is denied;
- over HTTP, an ``admin:read`` token may call read tools but NOT action tools;
- over stdio (no HTTP request), the gate is skipped (OS-user trust).
"""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken
from fastmcp.exceptions import ToolError

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware
from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string


class _FakeRequest:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


class _FakeMessage:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeContext:
    def __init__(self, tool_name: str) -> None:
        self.message = _FakeMessage(tool_name)


def _tok(*perms: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=tuple(perms))


def _patch_http(monkeypatch: pytest.MonkeyPatch, headers: dict[str, str] | None) -> None:
    """Patch ``get_http_request``: dict → HTTP request; None → stdio (RuntimeError)."""

    def fake_get() -> _FakeRequest:
        if headers is None:
            raise RuntimeError("no active HTTP request (stdio)")
        return _FakeRequest(headers)

    monkeypatch.setattr("fastmcp.server.dependencies.get_http_request", fake_get)


async def _call_next(_context: object) -> str:
    return "OK"


@pytest.mark.asyncio
async def test_http_missing_bearer_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {})  # HTTP request present, no Authorization header
    mw = ForgeMcpAuthMiddleware()
    with pytest.raises(ToolError, match="Authentication required"):
        await mw.on_call_tool(_FakeContext("search_docs"), _call_next)


@pytest.mark.asyncio
async def test_http_valid_read_token_allows_read_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    mw = ForgeMcpAuthMiddleware()
    assert await mw.on_call_tool(_FakeContext("search_docs"), _call_next) == "OK"


@pytest.mark.asyncio
async def test_http_bearer_is_available_only_during_the_tool_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer scoped"})
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    mw = ForgeMcpAuthMiddleware()

    async def call_next(_context: object) -> str:
        assert resolve_operator_bearer_string() == "scoped"
        return "OK"

    assert await mw.on_call_tool(_FakeContext("search_docs"), call_next) == "OK"
    _patch_http(monkeypatch, None)
    assert resolve_operator_bearer_string() == ""


def test_mcp_request_bearer_is_used_after_task_context_is_split(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer request-scoped"})

    assert resolve_operator_bearer_string() == "request-scoped"


@pytest.mark.asyncio
async def test_http_read_token_denied_for_action_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    mw = ForgeMcpAuthMiddleware()
    with pytest.raises(ToolError, match="run_tests"):
        await mw.on_call_tool(_FakeContext("run_tests"), _call_next)


@pytest.mark.asyncio
async def test_http_write_token_allows_action_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )
    mw = ForgeMcpAuthMiddleware()
    assert await mw.on_call_tool(_FakeContext("run_tests"), _call_next) == "OK"


@pytest.mark.asyncio
async def test_stdio_is_not_gated(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, None)  # stdio → no HTTP request
    # No bearer and no token verification configured — must still pass through,
    # because stdio trusts the OS user.
    mw = ForgeMcpAuthMiddleware()
    assert await mw.on_call_tool(_FakeContext("run_tests"), _call_next) == "OK"
