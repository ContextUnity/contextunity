"""ExecuteDispatcher and StreamDispatcher mixin."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError

from contextunity.router.core.context import (
    reset_current_access_token,
    set_current_access_token,
)
from contextunity.router.cortex.dispatcher import invoke_dispatcher, stream_dispatcher
from contextunity.router.cortex.types import ExecutionMetadata, MessageDict
from contextunity.router.service.decorators import grpc_error_handler, grpc_stream_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import (
    DispatcherResponsePayload,
    ExecuteDispatcherPayload,
    StreamDispatcherEventPayload,
)
from contextunity.router.service.security import validate_dispatcher_access
from contextunity.router.service.shield_check import check_user_input

from .helpers import _resolve_tenant_id
from .types import TenantConfigMap

logger = get_contextunit_logger(__name__)


class DispatcherExecutionMixin:
    """Mixin providing ``ExecuteDispatcher`` and ``StreamDispatcher`` gRPC handlers."""

    _project_configs: TenantConfigMap = {}

    @grpc_error_handler
    async def ExecuteDispatcher(self, request, context):
        """Execute the dispatcher agent (unary RPC).

        Validates access, runs Shield, invokes the dispatcher graph,
        and serializes the conversation response.

        Raises:
            ConfigurationError: If the payload is invalid.
            SecurityError: If the token or Shield check fails.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:  # graceful-degrade: dispatch error logged and returned
            raise ConfigurationError(f"Invalid dispatcher payload: {e}") from e

        token = validate_dispatcher_access(unit, context)
        tenant_id = _resolve_tenant_id(token)

        messages: list[MessageDict] = [
            MessageDict(role=msg.role, content=msg.content) for msg in params.messages
        ]

        # Shield firewall check
        last_user_msg = next(
            (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), ""
        )
        if last_user_msg:
            guard_result = await check_user_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=tenant_id,
            )
            if guard_result.blocked:
                raise SecurityError(f"Shield blocked input: {guard_result.reason}")

        # Inject model_key, project prompt and project_config
        dispatch_metadata = ExecutionMetadata(**params.metadata)
        if params.model_key:
            dispatch_metadata["model_key"] = params.model_key

        project_config = self._project_configs.get(tenant_id, {})
        dispatch_metadata["project_config"] = project_config
        planner_prompt = project_config.get("planner_prompt")
        if isinstance(planner_prompt, str) and planner_prompt:
            dispatch_metadata["system_prompt"] = planner_prompt

        token_ref = set_current_access_token(token)
        try:
            result = await invoke_dispatcher(
                messages=messages,
                tenant_id=tenant_id,
                session_id=params.session_id,
                platform=params.platform,
                metadata=dispatch_metadata,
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
                if hasattr(msg, "type"):
                    role = "assistant"
                    if msg.type == "human":
                        role = "user"
                    elif msg.type == "system":
                        role = "system"
                    elif msg.type == "tool":
                        role = "tool"

                    content = getattr(msg, "content", "")
                    if not isinstance(content, (str, list)):
                        content = str(content)

                    response_messages.append({"role": role, "content": content})
                elif isinstance(msg, dict):
                    response_messages.append(
                        {
                            "role": msg.get("role") or msg.get("type") or "assistant",
                            "content": msg.get("content") or "",
                        }
                    )

        response_payload = DispatcherResponsePayload(
            messages=response_messages,
            session_id=params.session_id,
            metadata={
                "iteration": result.get("iteration", 0),
                "platform": params.platform,
                **result.get("metadata", {}),
            },
        )

        return make_response(
            payload=response_payload.model_dump(),
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    @grpc_stream_error_handler
    async def StreamDispatcher(self, request, context):
        """Stream dispatcher agent execution with per-event progress.

        Yields event payloads for each dispatcher iteration, then
        delegates cleanup to the token context manager.

        Raises:
            ConfigurationError: If the payload is invalid.
            SecurityError: If the token or Shield check fails.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:  # graceful-degrade: dispatch error logged and returned
            logger.exception("Dispatcher payload validation failed: %s", type(e).__name__)
            raise ConfigurationError("Invalid dispatcher payload") from e

        token = validate_dispatcher_access(unit, context)
        tenant_id = _resolve_tenant_id(token)

        messages: list[MessageDict] = [
            MessageDict(role=msg.role, content=msg.content) for msg in params.messages
        ]

        # Shield firewall check
        last_user_msg = next(
            (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), ""
        )
        if last_user_msg:
            guard_result = await check_user_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=tenant_id,
            )
            if guard_result.blocked:
                raise SecurityError(f"Shield blocked input: {guard_result.reason}")

        # Inject project_config to stream metadata as well
        dispatch_metadata = ExecutionMetadata(**params.metadata)
        project_config = self._project_configs.get(tenant_id, {})
        dispatch_metadata["project_config"] = project_config

        token_ref = set_current_access_token(token)
        try:

            def _to_dict(obj: object) -> dict[str, object]:
                """Coerce to ``dict[str, object]`` for protobuf."""
                return (
                    {str(k): v for k, v in obj.items()}
                    if isinstance(obj, dict)
                    else {"output": obj}
                )

            async for event in stream_dispatcher(
                messages=messages,
                tenant_id=tenant_id,
                session_id=params.session_id,
                platform=params.platform,
                metadata=dispatch_metadata,
                max_iterations=params.max_iterations,
                allowed_tools=params.allowed_tools,
                denied_tools=params.denied_tools,
                access_token=token,
            ):
                event_type = event.get("event_type", "unknown")
                event_data = event.get("data", event)

                event_payload = StreamDispatcherEventPayload(
                    event_type=str(event_type),
                    data=_to_dict(event_data),
                    timestamp=None,
                )

                yield make_response(
                    payload=_to_dict(event_payload.model_dump()),
                    trace_id=str(unit.trace_id),
                    security=unit.security,
                )
        finally:
            reset_current_access_token(token_ref)
