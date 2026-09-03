"""Fail-closed authorization tests for HTTP/SSE Forge MCP tool calls.

stdio uses a separate server and never installs this middleware. Consequently,
missing HTTP request context here is an authentication failure, not stdio.
"""

from __future__ import annotations

import asyncio

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp.types import CallToolRequestParams, TextContent

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware
from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string


class _FakeRequest:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


def _tok(*perms: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=tuple(perms))


def _context(tool_name: str) -> MiddlewareContext[CallToolRequestParams]:
    return MiddlewareContext(message=CallToolRequestParams(name=tool_name))


def _patch_http(monkeypatch: pytest.MonkeyPatch, headers: dict[str, str] | None) -> None:
    """Patch ``get_http_request``; None simulates missing HTTP request context."""

    def fake_get() -> _FakeRequest:
        if headers is None:
            raise RuntimeError("no active HTTP request context")
        return _FakeRequest(headers)

    monkeypatch.setattr("fastmcp.server.dependencies.get_http_request", fake_get)


async def _call_next(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
    assert context.message.name
    return ToolResult(content=[TextContent(type="text", text="OK")])


def _verified_read_bearer(_bearer: str | None) -> ContextToken:
    return _tok(Permissions.ADMIN_READ)


@pytest.mark.asyncio
async def test_http_bearer_is_available_only_during_the_tool_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer scoped"})
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _verified_read_bearer)
    mw = ForgeMcpAuthMiddleware()

    async def call_next(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        assert context.message.name == "get_doc_job_status"
        assert await asyncio.create_task(_child_task_bearer()) == "scoped"
        return ToolResult(content=[TextContent(type="text", text="OK")])

    result = await mw.on_call_tool(_context("get_doc_job_status"), call_next)
    assert result.content == [TextContent(type="text", text="OK")]
    _patch_http(monkeypatch, None)
    assert resolve_operator_bearer_string() == ""


async def _child_task_bearer() -> str:
    return resolve_operator_bearer_string()


@pytest.mark.asyncio
async def test_missing_http_request_context_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, None)
    mw = ForgeMcpAuthMiddleware()

    with pytest.raises(ToolError, match="Authentication context unavailable"):
        await mw.on_call_tool(_context("get_doc_job_status"), _call_next)


@pytest.mark.asyncio
async def test_http_unknown_tool_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_http(monkeypatch, {"authorization": "Bearer abc"})

    def verified_admin_bearer(_bearer: str | None) -> ContextToken:
        return _tok(Permissions.ADMIN_ALL)

    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", verified_admin_bearer)
    mw = ForgeMcpAuthMiddleware()

    with pytest.raises(ToolError, match="not authorized"):
        await mw.on_call_tool(_context("future_mutating_tool"), _call_next)
