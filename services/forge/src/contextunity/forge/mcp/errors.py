"""Sanitized ContextUnity exception adaptation at the Forge MCP boundary."""

from __future__ import annotations

import json

import mcp.types as mt
from contextunity.core.exceptions import ContextUnityError
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp import McpError

from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError


def _contextunity_error(error: BaseException) -> ContextUnityError | None:
    """Find one typed cause across a bounded explicit or implicit chain."""
    current: BaseException | None = error
    seen: set[int] = set()
    for _ in range(8):
        if current is None or id(current) in seen:
            return None
        seen.add(id(current))
        if isinstance(current, ContextUnityError):
            return current
        current = current.__cause__ or current.__context__
    return None


def _public_error_details(error: ContextUnityError) -> dict[str, object]:
    """Expose only the bounded, typed fields from the lease mismatch error."""
    if not isinstance(error, McpWriteContractMismatchError):
        return {}
    string_values = (error.active_name, error.active_hash, error.client_hash)
    if error.active_pid < 1 or not all(
        0 < len(value) <= 80 and value.isprintable() for value in string_values
    ):
        return {}
    return {
        "active_pid": error.active_pid,
        "active_name": error.active_name,
        "active_hash": error.active_hash,
        "client_hash": error.client_hash,
    }


def _error_payload(error: ContextUnityError) -> str:
    """Project one typed service error into stable, sanitized MCP error JSON."""
    retryable = getattr(error, "retryable", False)
    remedy = getattr(error, "remedy", None)
    data: dict[str, object] = {
        "error_code": error.code,
        "message": error.message,
        "retryable": bool(retryable),
        **_public_error_details(error),
    }
    if isinstance(remedy, str) and remedy:
        data["remedy"] = remedy
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


class ContextUnityMcpErrorMiddleware(Middleware):
    """Preserve MCP failure semantics while exposing stable ContextUnity codes."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            return await call_next(context)
        except ToolError as error:
            typed = _contextunity_error(error)
            if typed is None:
                raise
            raise ToolError(_error_payload(typed)) from None
        except McpError:
            raise
        except Exception as error:
            typed = _contextunity_error(error)
            if typed is None:
                tool_name = getattr(context.message, "name", "")
                if isinstance(tool_name, str) and tool_name:
                    raise ToolError(f"Error calling tool {tool_name!r}") from None
                raise ToolError("Error calling tool") from None
            raise ToolError(_error_payload(typed)) from None


__all__ = ["ContextUnityMcpErrorMiddleware"]
