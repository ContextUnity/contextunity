"""Dispatcher Agent gRPC Service.

Implements RouterService dispatcher methods with ContextUnit protocol
and SecurityScopes-based access control.
"""

from __future__ import annotations

import grpc
from contextcore import (
    ContextUnit,
    extract_token_from_grpc_metadata,
    get_context_unit_logger,
    router_pb2_grpc,
)
from contextcore.security import get_security_guard

from contextrouter.core import AccessManager, get_core_config
from contextrouter.cortex.runners.dispatcher import invoke_dispatcher, stream_dispatcher
from contextrouter.cortex.runtime_context import (
    reset_current_access_token,
    set_current_access_token,
)
from contextrouter.service.helpers import make_response, parse_unit
from contextrouter.service.payloads import (
    DispatcherResponsePayload,
    ExecuteDispatcherPayload,
    StreamDispatcherEventPayload,
)

logger = get_context_unit_logger(__name__)


def _validate_dispatcher_access(
    unit: ContextUnit, context, tenant_id: str | None = None
) -> object | None:
    """Validate dispatcher access token, scopes, and tenant access."""
    token = extract_token_from_grpc_metadata(context)
    config = get_core_config()

    if not config.security.enabled:
        return token

    if token is None:
        raise PermissionError("Missing ContextToken")
    if token.is_expired():
        raise PermissionError("ContextToken expired")

    access = AccessManager.from_core_config()
    try:
        access.verify_read(token, permission="dispatcher:execute")
    except PermissionError as e:
        raise PermissionError(str(e)) from e

    # If caller provided unit scopes, enforce capability checks against unit.
    if unit.security and (unit.security.read or unit.security.write):
        try:
            access.verify_unit_read(unit, token)
        except PermissionError as e:
            raise PermissionError(str(e)) from e

    # Tenant access validation: token must be authorized for requested tenant
    if tenant_id is not None and not token.can_access_tenant(tenant_id):
        raise PermissionError(
            f"Token not authorized for tenant '{tenant_id}'. "
            f"Allowed tenants: {list(token.allowed_tenants) or 'none'}"
        )

    return token


def grpc_error_handler(func):
    """Decorator for gRPC error handling."""

    async def wrapper(self, request, context):
        try:
            return await func(self, request, context)
        except ValueError as e:
            logger.error(f"Validation error in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details(str(e))
            # Return error response as ContextUnit
            unit = parse_unit(request)
            return make_response(
                payload={"error": str(e), "error_type": "validation"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )
        except PermissionError as e:
            logger.warning(f"Permission denied in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(e))
            unit = parse_unit(request)
            return make_response(
                payload={"error": str(e), "error_type": "permission_denied"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:permission_denied"],
                security=unit.security,
            )
        except Exception as e:
            logger.error(f"Unexpected error in {func.__name__}: {e}", exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Internal error: {str(e)}")
            unit = parse_unit(request)
            return make_response(
                payload={"error": str(e), "error_type": "internal"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )

    return wrapper


def grpc_stream_error_handler(func):
    """Decorator for gRPC streaming error handling."""

    async def wrapper(self, request, context):
        try:
            async for item in func(self, request, context):
                yield item
        except ValueError as e:
            logger.error(f"Validation error in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details(str(e))
            unit = parse_unit(request)
            yield make_response(
                payload={"error": str(e), "error_type": "validation"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )
        except PermissionError as e:
            logger.warning(f"Permission denied in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(e))
            unit = parse_unit(request)
            yield make_response(
                payload={"error": str(e), "error_type": "permission_denied"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:permission_denied"],
                security=unit.security,
            )
        except Exception as e:
            logger.error(f"Unexpected error in {func.__name__}: {e}", exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Internal error: {str(e)}")
            unit = parse_unit(request)
            yield make_response(
                payload={"error": str(e), "error_type": "internal"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )

    return wrapper


class DispatcherService(router_pb2_grpc.RouterServiceServicer):
    """Dispatcher Agent gRPC Service implementation."""

    def __init__(self) -> None:
        self._guard = get_security_guard()

    @grpc_error_handler
    async def ExecuteDispatcher(self, request, context):
        """Execute dispatcher agent (non-streaming).

        Request payload:
        {
            "tenant_id": "abc",
            "messages": [{"role": "user", "content": "..."}],
            "session_id": "optional",
            "platform": "grpc",
            "max_iterations": 10
        }

        Security: Requires "dispatcher:execute" read scope.
        """
        unit = parse_unit(request)

        token = _validate_dispatcher_access(unit, context)

        # Parse payload
        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        # Validate tenant access (token must be authorized for this tenant)
        token = _validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        # Convert messages to format expected by dispatcher
        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]

        # Shield firewall check — pre-LLM guard (auto-activates if contextshield installed)
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last_user_msg:
            guard_result = await self._guard.check_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=params.tenant_id or "",
            )
            if guard_result.blocked:
                raise PermissionError(f"Shield blocked: {guard_result.reason}")

        # Invoke dispatcher with tool permissions
        token_ref = set_current_access_token(token)
        try:
            result = await invoke_dispatcher(
                messages=messages,
                tenant_id=params.tenant_id,
                session_id=params.session_id,
                platform=params.platform,
                metadata=params.metadata,
                max_iterations=params.max_iterations,
                allowed_tools=params.allowed_tools,
                denied_tools=params.denied_tools,
                access_token=token,
            )
        finally:
            reset_current_access_token(token_ref)

        # Extract messages from result
        response_messages = []
        if "messages" in result:
            for msg in result["messages"]:
                if hasattr(msg, "content"):
                    response_messages.append(
                        {
                            "role": getattr(msg, "role", "assistant"),
                            "content": msg.content
                            if isinstance(msg.content, str)
                            else str(msg.content),
                        }
                    )
                elif isinstance(msg, dict):
                    response_messages.append(msg)

        # Build response payload
        response_payload = DispatcherResponsePayload(
            messages=response_messages,
            session_id=params.session_id,
            metadata={
                "iteration": result.get("iteration", 0),
                "platform": params.platform,
                **result.get("metadata", {}),
            },
        )

        # Return as ContextUnit
        return make_response(
            payload=response_payload.model_dump(),
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:dispatcher:execute"],
            security=unit.security,
        )

    @grpc_stream_error_handler
    async def StreamDispatcher(self, request, context):
        """Stream dispatcher agent execution.

        Request payload: Same as ExecuteDispatcher

        Security: Requires "dispatcher:execute" read scope.

        Yields: ContextUnit events with event_type and data.
        """
        unit = parse_unit(request)

        token = _validate_dispatcher_access(unit, context)

        # Parse payload
        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        # Validate tenant access (token must be authorized for this tenant)
        token = _validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        # Convert messages
        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]

        # Shield firewall check — pre-LLM guard
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last_user_msg:
            guard_result = await self._guard.check_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=params.tenant_id or "",
            )
            if guard_result.blocked:
                raise PermissionError(f"Shield blocked: {guard_result.reason}")

        # Stream dispatcher events with tool permissions
        token_ref = set_current_access_token(token)
        try:
            async for event in stream_dispatcher(
                messages=messages,
                tenant_id=params.tenant_id,
                session_id=params.session_id,
                platform=params.platform,
                metadata=params.metadata,
                max_iterations=params.max_iterations,
                allowed_tools=params.allowed_tools,
                denied_tools=params.denied_tools,
                access_token=token,
            ):
                # Convert event to ContextUnit
                event_payload = StreamDispatcherEventPayload(
                    event_type=event.get("event_type", "unknown"),
                    data=event.get("data", event),
                )

                yield make_response(
                    payload=event_payload.model_dump(),
                    trace_id=str(unit.trace_id),
                    provenance=list(unit.provenance) + ["router:dispatcher:stream"],
                    security=unit.security,
                )
        finally:
            reset_current_access_token(token_ref)


__all__ = ["DispatcherService"]
