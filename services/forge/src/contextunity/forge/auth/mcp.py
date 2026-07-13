"""Forge MCP HTTP bearer / ContextToken gate (WS-3).

When the MCP server runs in ``streamable-http`` or ``sse`` mode, inbound
tool calls MUST carry a valid ContextToken with at least ``admin:read``.
Action-tier tools (``run_ruff``, ``run_tests``) additionally require
``admin:write`` and are denied over HTTP unless the token carries that
permission.

stdio transport trusts the OS user and does NOT call this gate.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.permissions import Permissions
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware

from contextunity.forge.auth.operator_bearer import (
    reset_request_operator_bearer,
    set_request_operator_bearer,
)

if TYPE_CHECKING:
    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from fastmcp.tools.base import ToolResult
    from mcp.types import CallToolRequestParams

logger = get_contextunit_logger(__name__)

# Tools that require admin:write when accessed over HTTP transport.
# These are subprocess/mutation tools that MUST NOT be exposed read-only.
HTTP_WRITE_TOOLS: frozenset[str] = frozenset(
    {
        "run_ruff",
        "run_tests",
        "refresh_docs",
        "cleanup_stale",
    }
)


def verify_mcp_bearer(bearer: str | None) -> object | None:  # returns ContextToken | None
    """Verify an HTTP MCP bearer token and return the ContextToken.

    Returns ``None`` if the bearer is missing or verification fails.
    Logs a warning but never raises — callers must handle None as 401/403.
    """
    if not bearer:
        logger.warning("MCP HTTP: missing bearer token")
        return None

    from contextunity.forge.auth.middleware import verify_grpc_token

    token = verify_grpc_token(bearer)
    if token is None:
        logger.warning("MCP HTTP: bearer verification failed")
    return token


def check_mcp_tool_access(
    bearer: str | None,
    tool_name: str,
) -> tuple[bool, str]:
    """Check if the caller may invoke ``tool_name`` over HTTP transport.

    Returns:
        ``(allowed, reason)`` — if ``allowed`` is False, ``reason`` explains
        why (missing auth, insufficient permission, etc.).
    """
    token = verify_mcp_bearer(bearer)

    if token is None:
        return False, "Authentication required — provide a ContextToken with admin:read"

    # Use has_permission (not raw membership) so the permission hierarchy is
    # honoured: admin:all implies admin:read AND admin:write; admin:write implies
    # admin:read. A raw ``in token.permissions`` check would wrongly deny an
    # ``admin:all`` token that never lists ``admin:read`` explicitly.
    has_permission = getattr(token, "has_permission", None)
    if not callable(has_permission):
        return False, "Invalid token — cannot evaluate permissions"

    if not has_permission(Permissions.ADMIN_READ):
        return False, f"Insufficient permissions — {Permissions.ADMIN_READ} required"

    if tool_name in HTTP_WRITE_TOOLS and not has_permission(Permissions.ADMIN_WRITE):
        return (
            False,
            f"Tool '{tool_name}' requires {Permissions.ADMIN_WRITE} over HTTP transport. "
            "Use stdio transport for read-only tokens.",
        )

    return True, ""


def _http_bearer() -> tuple[bool, str | None]:
    """Return ``(is_http, bearer)`` for the in-flight request.

    ``get_http_request`` raises ``RuntimeError`` when there is no HTTP request
    (i.e. the stdio transport); we report ``is_http=False`` there so the caller
    can skip the gate and trust the OS user.
    """
    from fastmcp.server.dependencies import get_http_request

    try:
        request = get_http_request()
    except RuntimeError:
        return False, None
    auth = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return True, (auth[7:].strip() or None)
    return True, (auth.strip() or None)


class ForgeMcpAuthMiddleware(Middleware):
    """Enforce :func:`check_mcp_tool_access` on every HTTP tool call.

    stdio transport carries no HTTP request, so the gate is skipped there (the
    OS user is trusted). Over HTTP every ``tools/call`` must present a valid
    ContextToken bearer with at least ``admin:read``; action-tier tools also
    require ``admin:write``.
    """

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        is_http, bearer = _http_bearer()
        # stdio (no HTTP request) → trust OS user, do not gate.
        if is_http:
            tool_name = getattr(context.message, "name", "") or ""
            allowed, reason = check_mcp_tool_access(bearer, tool_name)
            if not allowed:
                logger.warning("MCP HTTP: denied tool %r — %s", tool_name, reason)
                raise ToolError(reason)
            context_token = set_request_operator_bearer(bearer)
            try:
                return await call_next(context)
            finally:
                reset_request_operator_bearer(context_token)
        return await call_next(context)


__all__ = [
    "HTTP_WRITE_TOOLS",
    "ForgeMcpAuthMiddleware",
    "check_mcp_tool_access",
    "verify_mcp_bearer",
]
