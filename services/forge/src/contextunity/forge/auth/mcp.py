"""Forge MCP HTTP bearer / ContextToken gate (WS-3).

When the MCP server runs in ``streamable-http`` or ``sse`` mode, every inbound
tool call and resource read MUST carry a valid ContextToken. The closed registry assigns
``admin:read`` or ``admin:write`` to job tools and ``brain:read`` to
memory reads, CellEdge traversal, and Engram Views. Consolidation triggers require
``brain:write`` here and Brain independently requires ``admin:write`` as well.

stdio transport trusts the OS user and does NOT call this gate.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.permissions import Permissions
from fastmcp.exceptions import ResourceError, ToolError
from fastmcp.server.middleware import Middleware

from contextunity.forge.auth.operator_bearer import (
    reset_request_operator_bearer,
    set_request_operator_bearer,
)

if TYPE_CHECKING:
    from fastmcp.resources.base import ResourceResult
    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from fastmcp.tools.base import ToolResult
    from mcp.types import CallToolRequestParams, ReadResourceRequestParams

logger = get_contextunit_logger(__name__)

# Closed HTTP authorization registry. New tools are denied until their required
# permission is explicitly declared here; stdio tools are intentionally absent.
HTTP_TOOL_PERMISSIONS = MappingProxyType(
    {
        "get_doc_job_status": Permissions.ADMIN_READ,
        "enqueue_doc_delete": Permissions.ADMIN_WRITE,
        "enqueue_doc_refresh": Permissions.ADMIN_WRITE,
        "enqueue_doc_rename": Permissions.ADMIN_WRITE,
        "search_cells": Permissions.BRAIN_READ,
        "retrieve_context_explanation": Permissions.BRAIN_READ,
        "start_consolidation": Permissions.BRAIN_WRITE,
        "get_consolidation_run": Permissions.BRAIN_READ,
        "explain_consolidation_run": Permissions.BRAIN_READ,
        "traverse_cell_graph": Permissions.BRAIN_READ,
        "get_engram_view": Permissions.BRAIN_READ,
        "focus_engram_view": Permissions.BRAIN_READ,
        "expand_engram_view": Permissions.BRAIN_READ,
    }
)
_ENGRAM_RESOURCE_PREFIX = "engram://view/"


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
    required_permission = HTTP_TOOL_PERMISSIONS.get(tool_name)
    if required_permission is None:
        return False, f"Tool '{tool_name}' is not authorized for HTTP transport"

    token = verify_mcp_bearer(bearer)
    if token is None:
        return (
            False,
            f"Authentication required — provide a ContextToken with {required_permission}",
        )

    # Use has_permission (not raw membership) so the permission hierarchy is
    # honoured: admin:all implies both admin:read and admin:write.
    has_permission = getattr(token, "has_permission", None)
    if not callable(has_permission):
        return False, "Invalid token — cannot evaluate permissions"
    if not has_permission(required_permission):
        return (
            False,
            f"Tool '{tool_name}' requires {required_permission} over HTTP transport.",
        )
    return True, ""


def check_mcp_resource_access(bearer: str | None, uri: str) -> tuple[bool, str]:
    """Authorize only the closed authenticated Engram resource namespace."""
    if not uri.startswith(_ENGRAM_RESOURCE_PREFIX):
        return False, "Resource is not authorized for HTTP transport"
    token = verify_mcp_bearer(bearer)
    if token is None:
        return (
            False,
            f"Authentication required — provide a ContextToken with {Permissions.BRAIN_READ}",
        )
    has_permission = getattr(token, "has_permission", None)
    if not callable(has_permission):
        return False, "Invalid token — cannot evaluate permissions"
    if not has_permission(Permissions.BRAIN_READ):
        return False, f"Engram resource requires {Permissions.BRAIN_READ} over HTTP transport."
    return True, ""


def _http_bearer() -> str | None:
    """Return a strict Bearer credential or fail closed without HTTP context."""
    from fastmcp.server.dependencies import get_http_request

    try:
        request = get_http_request()
    except RuntimeError as error:
        raise ToolError("Authentication context unavailable") from error
    auth = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    return auth[7:].strip() or None


class ForgeMcpAuthMiddleware(Middleware):
    """Enforce closed bearer admission on every HTTP tool call and resource read.

    This middleware is installed only on authenticated HTTP/SSE servers. stdio
    uses a separate server instance and never installs this middleware. Missing
    HTTP request context therefore fails closed instead of being inferred as stdio.
    """

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        bearer = _http_bearer()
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

    async def on_read_resource(
        self,
        context: MiddlewareContext[ReadResourceRequestParams],
        call_next: CallNext[ReadResourceRequestParams, ResourceResult],
    ) -> ResourceResult:
        bearer = _http_bearer()
        uri = str(context.message.uri)
        allowed, reason = check_mcp_resource_access(bearer, uri)
        if not allowed:
            logger.warning("MCP HTTP: denied resource %r — %s", uri, reason)
            raise ResourceError(reason)
        context_token = set_request_operator_bearer(bearer)
        try:
            return await call_next(context)
        finally:
            reset_request_operator_bearer(context_token)


__all__ = [
    "HTTP_TOOL_PERMISSIONS",
    "ForgeMcpAuthMiddleware",
    "check_mcp_resource_access",
    "check_mcp_tool_access",
    "verify_mcp_bearer",
]
