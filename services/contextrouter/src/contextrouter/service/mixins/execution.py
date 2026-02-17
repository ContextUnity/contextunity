"""Execution mixin — ExecuteAgent, StreamAgent, ExecuteDispatcher, StreamDispatcher."""

from __future__ import annotations

from contextcore import get_context_unit_logger

from contextrouter.core.registry import graph_registry
from contextrouter.cortex.runners.dispatcher import invoke_dispatcher, stream_dispatcher
from contextrouter.cortex.runtime_context import (
    reset_current_access_token,
    set_current_access_token,
)
from contextrouter.service.decorators import grpc_error_handler, grpc_stream_error_handler
from contextrouter.service.helpers import make_response, parse_unit
from contextrouter.service.payloads import (
    DispatcherResponsePayload,
    ExecuteAgentPayload,
    ExecuteDispatcherPayload,
    StreamDispatcherEventPayload,
)
from contextrouter.service.security import sanitize_for_struct, validate_dispatcher_access

logger = get_context_unit_logger(__name__)


class ExecutionMixin:
    """Mixin providing ExecuteAgent, ExecuteDispatcher, StreamDispatcher handlers."""

    @grpc_error_handler
    async def ExecuteAgent(self, request, context):
        """Execute a specific named agent/graph.

        Request payload: ExecuteAgentPayload (tenant_id, agent_id, input, config)
        """
        unit = parse_unit(request)

        try:
            params = ExecuteAgentPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        token = validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        graph_name = params.agent_id

        # Resolve graph from registry
        if not graph_registry.has(graph_name):
            mapped_name = self._project_graphs.get(params.tenant_id)
            if mapped_name and mapped_name == graph_name:
                pass
            elif project_graph := self._project_graphs.get(graph_name):
                graph_name = project_graph
            else:
                if not graph_registry.has(graph_name):
                    default_graph = self._project_graphs.get(params.tenant_id)
                    if default_graph:
                        logger.info(
                            "Using default graph '%s' for tenant '%s'",
                            default_graph,
                            params.tenant_id,
                        )
                        graph_name = default_graph
                    else:
                        raise ValueError(f"Graph '{graph_name}' not found")

        builder = graph_registry.get(graph_name)
        graph = builder()

        # Inject project config to preserve agent persona
        project_config = self._project_configs.get(params.tenant_id, {})
        execution_input = params.input.copy()
        metadata = execution_input.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}

        if not metadata.get("system_prompt") and project_config.get("planner_prompt"):
            metadata["system_prompt"] = project_config["planner_prompt"]
        execution_input["metadata"] = metadata

        token_ref = set_current_access_token(token)
        try:
            result = await graph.ainvoke(execution_input, config=params.config)

            if isinstance(result, dict) and "messages" in result:
                serialized = []
                for m in result["messages"]:
                    if hasattr(m, "model_dump"):
                        serialized.append(m.model_dump())
                    elif hasattr(m, "dict"):
                        serialized.append(m.dict())
                    else:
                        serialized.append(m)
                result["messages"] = serialized
        finally:
            reset_current_access_token(token_ref)

        if isinstance(result, dict):
            result = sanitize_for_struct(result)

        return make_response(
            payload=result if isinstance(result, dict) else {"output": result},
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + [f"router:agent:{graph_name}"],
            security=unit.security,
        )

    @grpc_stream_error_handler
    async def StreamAgent(self, request, context):
        """Stream agent/graph execution with real-time progress events.

        Yields ContextUnit events:
          - event_type="progress": {node, step} for each completed node
          - event_type="result":   full graph state (same as ExecuteAgent response)
        """
        unit = parse_unit(request)

        try:
            params = ExecuteAgentPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        token = validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        graph_name = params.agent_id

        # Resolve graph (same logic as ExecuteAgent)
        if not graph_registry.has(graph_name):
            mapped_name = self._project_graphs.get(params.tenant_id)
            if mapped_name and mapped_name == graph_name:
                pass
            elif project_graph := self._project_graphs.get(graph_name):
                graph_name = project_graph
            else:
                if not graph_registry.has(graph_name):
                    default_graph = self._project_graphs.get(params.tenant_id)
                    if default_graph:
                        graph_name = default_graph
                    else:
                        raise ValueError(f"Graph '{graph_name}' not found")

        builder = graph_registry.get(graph_name)
        graph = builder()

        # Inject project config
        project_config = self._project_configs.get(params.tenant_id, {})
        execution_input = params.input.copy()
        metadata = execution_input.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}
        if not metadata.get("system_prompt") and project_config.get("planner_prompt"):
            metadata["system_prompt"] = project_config["planner_prompt"]
        execution_input["metadata"] = metadata

        token_ref = set_current_access_token(token)
        final_state = {}
        prev_steps_len = 0
        try:
            async for state_snapshot in graph.astream(
                execution_input, config=params.config, stream_mode="values"
            ):
                # state_snapshot is the full accumulated state after each node
                if not isinstance(state_snapshot, dict):
                    continue

                final_state = state_snapshot

                # Detect which node just ran via new _steps entries
                steps = state_snapshot.get("_steps", [])
                step_info = {}
                node_name = "unknown"
                if len(steps) > prev_steps_len:
                    latest = steps[-1]
                    step_info = latest
                    node_name = latest.get("tool", "unknown")
                    prev_steps_len = len(steps)
                else:
                    continue  # no new step — skip (e.g. initial state)

                yield make_response(
                    payload=sanitize_for_struct(
                        {
                            "event_type": "progress",
                            "node": node_name,
                            "step": step_info,
                        }
                    ),
                    trace_id=str(unit.trace_id),
                    provenance=list(unit.provenance) + [f"router:agent:{graph_name}:stream"],
                    security=unit.security,
                )
        finally:
            reset_current_access_token(token_ref)

        # Serialize messages in final state
        if "messages" in final_state:
            serialized = []
            for m in final_state["messages"]:
                if hasattr(m, "model_dump"):
                    serialized.append(m.model_dump())
                elif hasattr(m, "dict"):
                    serialized.append(m.dict())
                else:
                    serialized.append(m)
            final_state["messages"] = serialized

        if isinstance(final_state, dict):
            final_state = sanitize_for_struct(final_state)

        # Final result event
        yield make_response(
            payload={"event_type": "result", **final_state},
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + [f"router:agent:{graph_name}"],
            security=unit.security,
        )

    @grpc_error_handler
    async def ExecuteDispatcher(self, request, context):
        """Execute dispatcher agent (non-streaming).

        Security: Requires "dispatcher:execute" read scope.
        """
        unit = parse_unit(request)

        token = validate_dispatcher_access(unit, context)

        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        token = validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]

        # Shield firewall check
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last_user_msg:
            guard_result = await self._guard.check_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=params.tenant_id or "",
            )
            if guard_result.blocked:
                raise PermissionError(f"Shield blocked: {guard_result.reason}")

        # Inject model_key and project prompt
        dispatch_metadata = dict(params.metadata)
        if params.model_key:
            dispatch_metadata["model_key"] = params.model_key

        project_config = self._project_configs.get(params.tenant_id, {})
        if project_config.get("planner_prompt"):
            dispatch_metadata["system_prompt"] = project_config["planner_prompt"]

        token_ref = set_current_access_token(token)
        try:
            result = await invoke_dispatcher(
                messages=messages,
                tenant_id=params.tenant_id,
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
            provenance=list(unit.provenance) + ["router:dispatcher:execute"],
            security=unit.security,
        )

    @grpc_stream_error_handler
    async def StreamDispatcher(self, request, context):
        """Stream dispatcher agent execution.

        Security: Requires "dispatcher:execute" read scope.

        Yields: ContextUnit events with event_type and data.
        """
        unit = parse_unit(request)

        token = validate_dispatcher_access(unit, context)

        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        token = validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]

        # Shield firewall check
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last_user_msg:
            guard_result = await self._guard.check_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=params.tenant_id or "",
            )
            if guard_result.blocked:
                raise PermissionError(f"Shield blocked: {guard_result.reason}")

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


__all__ = ["ExecutionMixin"]
