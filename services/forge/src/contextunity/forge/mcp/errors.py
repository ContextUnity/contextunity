"""Sanitized ContextUnity exception adaptation at the Forge MCP boundary."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import mcp_types as mt
from contextunity.core.exceptions import ContextUnityError
from fastmcp.exceptions import ResourceError, ToolError
from fastmcp.exceptions import ValidationError as FastMCPValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from pydantic import ValidationError as PydanticValidationError

from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError

if TYPE_CHECKING:
    from fastmcp.resources.base import ResourceResult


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


def _validation_error(error: PydanticValidationError) -> LocalEvidenceInvalidArgumentError:
    """Sanitize one schema failure without projecting rejected argument values."""
    details = error.errors(include_url=False, include_input=False)
    if not details:
        return LocalEvidenceInvalidArgumentError("Invalid tool arguments")
    detail = details[0]
    location = detail.get("loc", ())
    field = location[0] if location else None
    if not isinstance(field, str) or not field.isidentifier() or len(field) > 64:
        return LocalEvidenceInvalidArgumentError("Invalid tool arguments")
    context = detail.get("ctx")
    constraint = context if isinstance(context, dict) else {}
    error_type = detail.get("type")
    if error_type == "less_than_equal" and isinstance(constraint.get("le"), (int, float)):
        return LocalEvidenceInvalidArgumentError(f"{field} must be at most {constraint['le']}")
    if error_type == "greater_than_equal" and isinstance(constraint.get("ge"), (int, float)):
        return LocalEvidenceInvalidArgumentError(f"{field} must be at least {constraint['ge']}")
    if error_type == "missing":
        return LocalEvidenceInvalidArgumentError(f"{field} is required")
    return LocalEvidenceInvalidArgumentError(f"{field} is invalid")


def _fastmcp_validation_error(
    error: FastMCPValidationError,
) -> LocalEvidenceInvalidArgumentError:
    """Project FastMCP's pre-tool schema error without exposing its detail."""
    cause = error.__cause__
    if isinstance(cause, PydanticValidationError):
        return _validation_error(cause)
    return LocalEvidenceInvalidArgumentError("Invalid tool arguments")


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
        except FastMCPValidationError as error:
            raise ToolError(_error_payload(_fastmcp_validation_error(error))) from None
        except PydanticValidationError as error:
            raise ToolError(_error_payload(_validation_error(error))) from None
        except Exception as error:
            typed = _contextunity_error(error)
            if typed is None:
                tool_name = getattr(context.message, "name", "")
                if isinstance(tool_name, str) and tool_name:
                    raise ToolError(f"Error calling tool {tool_name!r}") from None
                raise ToolError("Error calling tool") from None
            raise ToolError(_error_payload(typed)) from None

    async def on_read_resource(
        self,
        context: MiddlewareContext[mt.ReadResourceRequestParams],
        call_next: CallNext[mt.ReadResourceRequestParams, ResourceResult],
    ) -> ResourceResult:
        try:
            return await call_next(context)
        except ResourceError as error:
            typed = _contextunity_error(error)
            if typed is None:
                raise
            raise ResourceError(_error_payload(typed)) from None
        except FastMCPValidationError as error:
            raise ResourceError(_error_payload(_fastmcp_validation_error(error))) from None
        except PydanticValidationError as error:
            raise ResourceError(_error_payload(_validation_error(error))) from None
        except Exception as error:
            typed = _contextunity_error(error)
            if typed is None:
                raise ResourceError("Error reading resource") from None
            raise ResourceError(_error_payload(typed)) from None


__all__ = ["ContextUnityMcpErrorMiddleware"]
