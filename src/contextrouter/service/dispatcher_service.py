"""Dispatcher Agent gRPC Service.

Implements RouterService dispatcher methods with ContextUnit protocol
and SecurityScopes-based access control.
"""

from __future__ import annotations

import logging
from typing import Any

import grpc
from contextcore import (
    ContextUnit,
    SecurityScopes,
    get_context_unit_logger,
    router_pb2_grpc,
)

from contextrouter.cortex.runners.dispatcher import invoke_dispatcher, stream_dispatcher
from contextrouter.service.helpers import check_security_scopes, make_response, parse_unit
from contextrouter.service.payloads import (
    DispatcherResponsePayload,
    ExecuteDispatcherPayload,
    MessagePayload,
    StreamDispatcherEventPayload,
)

logger = get_context_unit_logger(__name__)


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
        
        # Check security scopes
        if not check_security_scopes(unit, required_read=["dispatcher:execute"]):
            raise PermissionError(
                "Missing required security scope: dispatcher:execute. "
                f"Available scopes: read={unit.security.read if unit.security else []}"
            )
        
        # Parse payload
        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e
        
        # Convert messages to format expected by dispatcher
        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]
        
        # Invoke dispatcher with tool permissions
        result = await invoke_dispatcher(
            messages=messages,
            session_id=params.session_id,
            platform=params.platform,
            metadata=params.metadata,
            max_iterations=params.max_iterations,
            allowed_tools=params.allowed_tools,
            denied_tools=params.denied_tools,
        )
        
        # Extract messages from result
        response_messages = []
        if "messages" in result:
            for msg in result["messages"]:
                if hasattr(msg, "content"):
                    response_messages.append({
                        "role": getattr(msg, "role", "assistant"),
                        "content": msg.content if isinstance(msg.content, str) else str(msg.content),
                    })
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
        
        # Check security scopes
        if not check_security_scopes(unit, required_read=["dispatcher:execute"]):
            raise PermissionError(
                "Missing required security scope: dispatcher:execute. "
                f"Available scopes: read={unit.security.read if unit.security else []}"
            )
        
        # Parse payload
        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e
        
        # Convert messages
        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]
        
        # Stream dispatcher events with tool permissions
        async for event in stream_dispatcher(
            messages=messages,
            session_id=params.session_id,
            platform=params.platform,
            metadata=params.metadata,
            max_iterations=params.max_iterations,
            allowed_tools=params.allowed_tools,
            denied_tools=params.denied_tools,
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


__all__ = ["DispatcherService"]
