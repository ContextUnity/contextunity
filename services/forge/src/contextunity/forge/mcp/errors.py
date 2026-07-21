"""Sanitized ContextUnity exception adaptation at the Forge MCP boundary."""

from __future__ import annotations

import json
from typing import Any

import mcp.types as mt
from contextunity.core.exceptions import ContextUnityError
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from mcp import McpError


def _contextunity_error(error: BaseException) -> ContextUnityError | None:
    """Find one typed cause without traversing an unbounded exception chain."""
    current: BaseException | None = error
    for _ in range(8):
        if isinstance(current, ContextUnityError):
            return current
        current = current.__cause__
        if current is None:
            return None
    return None


def _error_payload(error: ContextUnityError) -> str:
    """Project one typed service error into stable, sanitized MCP error JSON."""
    retryable = getattr(error, "retryable", False)
    remedy = getattr(error, "remedy", None)
    data: dict[str, object] = {
        "error_code": error.code,
        "message": error.message,
        "retryable": bool(retryable),
    }
    if isinstance(remedy, str) and remedy:
        data["remedy"] = remedy
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


class ContextUnityMcpErrorMiddleware(Middleware):
    """Preserve MCP failure semantics while exposing stable ContextUnity codes."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, Any],
    ) -> Any:
        try:
            return await call_next(context)
        except McpError:
            raise
        except Exception as error:
            typed = _contextunity_error(error)
            if typed is None:
                raise
            raise ToolError(_error_payload(typed)) from error


__all__ = ["ContextUnityMcpErrorMiddleware"]
