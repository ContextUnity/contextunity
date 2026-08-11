"""Fail-closed authorization tests for HTTP/SSE Forge MCP tool calls.

stdio uses a separate server and never installs this middleware. Consequently,
missing HTTP request context here is an authentication failure, not stdio.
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
    """Patch ``get_http_request``; None simulates missing HTTP request context."""

    def fake_get() -> _FakeRequest:
        if headers is None:
            raise RuntimeError("no active HTTP request context")
        return _FakeRequest(headers)

    monkeypatch.setattr("fastmcp.server.dependencies.get_http_request", fake_get)


async def _call_next(_context: object) -> str:
    return "OK"


@pytest.mark.asyncio
async def test_http_missing_bearer_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {})  # HTTP request present, no Authorization header
    mw = ForgeMcpAuthMiddleware()
    with pytest.raises(ToolError, match="Authentication required"):
        await mw.on_call_tool(_FakeContext("get_doc_job_status"), _call_next)


@pytest.mark.asyncio
async def test_http_valid_read_token_allows_read_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_READ))
    mw = ForgeMcpAuthMiddleware()
    assert await mw.on_call_tool(_FakeContext("get_doc_job_status"), _call_next) == "OK"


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

    assert await mw.on_call_tool(_FakeContext("get_doc_job_status"), call_next) == "OK"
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
    with pytest.raises(ToolError, match="enqueue_doc_refresh"):
        await mw.on_call_tool(_FakeContext("enqueue_doc_refresh"), _call_next)


@pytest.mark.asyncio
async def test_http_write_token_allows_action_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        lambda _b: _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
    )
    mw = ForgeMcpAuthMiddleware()
    assert await mw.on_call_tool(_FakeContext("enqueue_doc_refresh"), _call_next) == "OK"


@pytest.mark.asyncio
async def test_missing_http_request_context_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, None)
    mw = ForgeMcpAuthMiddleware()

    with pytest.raises(ToolError, match="Authentication context unavailable"):
        await mw.on_call_tool(_FakeContext("get_doc_job_status"), _call_next)


@pytest.mark.asyncio
async def test_http_unknown_tool_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", lambda _b: _tok(Permissions.ADMIN_ALL))
    mw = ForgeMcpAuthMiddleware()

    with pytest.raises(ToolError, match="not authorized"):
        await mw.on_call_tool(_FakeContext("future_mutating_tool"), _call_next)


@pytest.mark.asyncio
async def test_http_rejects_non_bearer_authorization_scheme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, {"authorization": "Basic abc"})
    mw = ForgeMcpAuthMiddleware()

    with pytest.raises(ToolError, match="Authentication required"):
        await mw.on_call_tool(_FakeContext("get_doc_job_status"), _call_next)
