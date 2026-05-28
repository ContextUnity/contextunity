"""Payload construction and config extraction for Router gRPC service handlers."""

from __future__ import annotations

import uuid

from contextunity.core.sdk.service_helpers import make_response, parse_unit


def router_error_response_factory(request: object, context: object, error: Exception) -> bytes:
    """Factory to create standardized ContextUnit error responses for Router.

    Used with contextunity.core.exceptions.grpc_error_handler to prevent gRPC aborts
    and instead return standard ContextUnity protocol payloads to clients.

    Security: error messages are sanitized per type to avoid leaking internal details.
    Full error details are available in server logs and gRPC trailing metadata.
    """
    from contextunity.core.exceptions import SecurityError

    if isinstance(error, SecurityError):
        error_type = "permission_denied"
        # Never leak auth internals (scopes, tenant lists, etc.)
        error_msg = "Permission denied"
    elif isinstance(error, ValueError):
        error_type = "validation"
        # ValueError messages are typically user-input validation — safe to show
        error_msg = str(error) or "Validation error"
    elif isinstance(error, PermissionError):
        error_type = "permission_denied"
        error_msg = "Permission denied"
    else:
        error_type = type(error).__name__
        error_msg = f"Internal error: {type(error).__name__}"

    try:
        unit = parse_unit(request)
        trace_id = str(unit.trace_id)
        security = unit.security
    except Exception:  # graceful-degrade: safe metric collection
        # Fallback if request is malformed
        trace_id = str(uuid.uuid4())
        security = None

    return make_response(
        payload={"error": error_msg, "error_type": error_type},
        trace_id=trace_id,
        security=security,
    )


__all__ = ["parse_unit", "make_response", "router_error_response_factory"]
