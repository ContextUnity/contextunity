"""ExecuteAgent and StreamAgent mixin -- handles unary and streaming agent invocation RPCs."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import nullcontext
from dataclasses import asdict, is_dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.types import is_json_dict as is_json_dict
from contextunity.core.types import is_object_dict, is_object_list
from grpc.aio import ServicerContext

from contextunity.router.core.context import (
    get_accumulated_provenance,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.modules.observability.astream_tracer_replay import (
    replay_astream_event_to_tracer,
)
from contextunity.router.service.decorators import grpc_stream_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.security import sanitize_for_struct
from contextunity.router.service.shield_check import check_user_input

from .agent_support import _destroy_pii_session, _payload_dict
from .agent_unary import UnaryAgentExecutionMixin
from .helpers import (
    _resolve_tenant_id,
    build_execution_token,
    build_run_config,
    extract_last_user_msg,
    extract_state_update_from_chain_output,
    merge_graph_state_update,
    merge_token_usage,
    prepare_execution,
    resolve_recursion_limit,
    serialize_messages,
)
from .runtime_evidence_finalizer import finalize_runtime_evidence
from .runtime_evidence_setup import setup_runtime_evidence
from .runtime_scope import reset_execution_scope, setup_execution_scope
from .types import ExecutionMetadata, GraphResult, ProjectConfigMap, ProjectGraphMap

if TYPE_CHECKING:
    from contextunity.router.service.execution_ports import DispatcherExecutionPorts

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit


class AgentExecutionMixin(UnaryAgentExecutionMixin):
    """Mixin providing ``ExecuteAgent`` and ``StreamAgent`` gRPC handlers."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: ProjectConfigMap = {}
    _execution_ports: DispatcherExecutionPorts
    ExecuteAgent = UnaryAgentExecutionMixin.ExecuteAgent

    @grpc_stream_error_handler
    async def StreamAgent(
        self, request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]
    ) -> AsyncIterator[ContextUnit]:
        """Stream agent/graph execution with per-node progress events.

        Yields ``progress`` and ``brain_event`` responses for each
        graph node, then a final ``result`` event with the full state.

        Raises:
            ConfigurationError: If the payload or graph config is invalid.
            SecurityError: If the token or Shield check fails.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteAgentPayload.model_validate(unit.payload or {})
        except Exception as e:  # graceful-degrade: execution cleanup must not mask primary error
            raise ConfigurationError(f"Invalid agent payload: {e}") from e

        token = self._execution_ports.access(unit, context)
        tenant_id = _resolve_tenant_id(token)

        resolved = self._execution_ports.resolve_graph(
            params.agent_id, tenant_id, self._project_graphs
        )
        graph_name, graph = resolved.name, resolved.graph

        # Extract user input for Shield
        last_user_msg = extract_last_user_msg(params.input)
        guard_result = None
        metadata: ExecutionMetadata = {}

        if last_user_msg:
            guard_result = await check_user_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=tenant_id,
            )
            if guard_result.blocked:
                raise SecurityError(f"Shield blocked input: {guard_result.reason}")

        execution_input, metadata, effective_user_id, callbacks, auto_tracer = prepare_execution(
            params,
            tenant_id,
            token,
            self._project_configs,
        )
        project_config = metadata.get("project_config")
        if project_config is None:
            raise SecurityError("Execution requires a trusted registered project config")

        t0 = time.monotonic()
        execution_failure: BaseException | None = None

        # Augment token with PII permissions and shield secrets so SecureTool checks pass
        execution_token = build_execution_token(
            token,
            agent_id=params.agent_id,
            platform=str(metadata.get("platform", "grpc")),
        )
        runtime_evidence = setup_runtime_evidence(
            token=token,
            tenant_id=tenant_id,
            graph_id=graph_name,
            trace_id=unit.trace_id,
            project_config=project_config,
            metadata=metadata,
            callbacks=callbacks,
            baseline_tracer=auto_tracer,
        )
        metadata = runtime_evidence.metadata
        callbacks = runtime_evidence.callbacks
        auto_tracer = runtime_evidence.auto_tracer
        execution_input["metadata"] = metadata

        token_ref = None
        accum_ref = None
        final_state: GraphResult = {}
        final_accum: list[str | tuple[str, ...]] = []
        execution_scope = setup_execution_scope()
        try:
            token_ref = set_current_access_token(execution_token)
            accum_ref = init_provenance_accumulator()
            with nullcontext():
                execution_input["metadata"] = metadata

                run_config = build_run_config(
                    params.graph_run_config,
                    callbacks,
                    default_recursion_limit=resolve_recursion_limit(
                        metadata.get("project_config"), graph_name, graph
                    ),
                )

                # astream_events: lifecycle visibility per node
                raw_nodes = getattr(graph, "nodes", None)
                graph_nodes: set[str] = set()
                if is_object_dict(raw_nodes):
                    graph_nodes = set(raw_nodes.keys())

                from contextunity.router.service.mixins.execution.helpers import (
                    iter_graph_events,
                )

                replay_owned: set[UUID] = set()
                async for event in iter_graph_events(
                    graph,
                    execution_input,
                    run_config=run_config,
                ):
                    # Feed event into tracer for Brain trace logging
                    # (callbacks are unreliable on astream_events path)
                    await replay_astream_event_to_tracer(
                        auto_tracer, event, replay_owned=replay_owned
                    )

                    kind = str(event.get("event", ""))
                    name = str(event.get("name", ""))

                    if kind == "on_custom_event" and name == "brain_event":
                        data = event.get("data")
                        brain_event_payload: object | None = None
                        # Brain events may arrive either as a dataclass
                        # (``BrainEvent`` from graph nodes) or as a dict when
                        # LangGraph serializes the custom event payload. Both
                        # shapes must propagate to the client SSE stream.
                        if is_dataclass(data) and not isinstance(data, type):
                            brain_event_payload = asdict(data)
                        elif is_object_dict(data):
                            inner = data.get("event")
                            if is_dataclass(inner) and not isinstance(inner, type):
                                brain_event_payload = asdict(inner)
                            elif is_object_dict(inner):
                                brain_event_payload = inner
                        if brain_event_payload is not None:
                            yield make_response(
                                payload=_payload_dict(
                                    sanitize_for_struct(
                                        {
                                            "event_type": "brain_event",
                                            "event": brain_event_payload,
                                        }
                                    )
                                ),
                                trace_id=str(unit.trace_id),
                                security=unit.security,
                            )
                        continue

                    if kind == "on_custom_event" and name in {
                        "text_delta",
                        "tool_start",
                        "tool_end",
                    }:
                        data = event.get("data")
                        if is_object_dict(data):
                            stream_payload: dict[str, object] = {"event_type": name}
                            call_id = data.get("call_id")
                            tool_name = data.get("name")
                            if name == "text_delta":
                                delta = data.get("delta")
                                node = data.get("node")
                                if (
                                    isinstance(delta, str)
                                    and delta
                                    and isinstance(node, str)
                                    and node
                                ):
                                    stream_payload.update({"delta": delta, "node": node})
                                else:
                                    continue
                            elif (
                                isinstance(call_id, str)
                                and call_id
                                and isinstance(tool_name, str)
                                and tool_name
                            ):
                                stream_payload.update({"call_id": call_id, "name": tool_name})
                                public_args = data.get("public_args")
                                if name == "tool_start" and is_json_dict(public_args):
                                    stream_payload["public_args"] = public_args
                            else:
                                continue
                            yield make_response(
                                payload=_payload_dict(sanitize_for_struct(stream_payload)),
                                trace_id=str(unit.trace_id),
                                security=unit.security,
                            )
                        continue

                    is_graph_node = name in graph_nodes
                    is_graph_root = name == "LangGraph"

                    if not is_graph_node and not is_graph_root:
                        continue

                    if kind == "on_chain_start" and is_graph_node:
                        data = event.get("data")
                        input_val: object = {}
                        # Use the same wide guard as on_chain_end so non-JSON
                        # values like datetime/Decimal don't silently produce
                        # empty progress on start while end accepts them.
                        if is_object_dict(data):
                            input_val = data.get("input", {})
                        # Sanitize the progress event payload before yielding
                        # to the SSE stream. Raw node input can carry
                        # datetime / UUID / Decimal / non-JSON objects that
                        # fail JSON encoding or leak PII.
                        delta_payload = _payload_dict(sanitize_for_struct(input_val))
                        delta_payload["event_type"] = "progress"
                        delta_payload["node"] = name
                        yield make_response(
                            payload=delta_payload,
                            trace_id=str(unit.trace_id),
                            security=unit.security,
                        )
                    elif kind == "on_chain_end" and (is_graph_node or is_graph_root):
                        data = event.get("data")
                        output: object = {}
                        if is_object_dict(data):
                            output = data.get("output", {})
                        state_update = extract_state_update_from_chain_output(output)
                        if state_update:
                            final_state = merge_graph_state_update(final_state, state_update)
                            steps_raw = state_update.get("_steps", [])
                            if is_object_list(steps_raw) and steps_raw and is_graph_node:
                                last_step = steps_raw[-1]
                                if is_object_dict(last_step):
                                    # Sanitize the per-step progress payload to
                                    # keep the SSE wire JSON-clean and PII-aware.
                                    event_payload = _payload_dict(sanitize_for_struct(last_step))
                                    event_payload["event_type"] = "progress"
                                    event_payload["node"] = name
                                    event_payload["step"] = sanitize_for_struct(last_step)

                                    yield make_response(
                                        payload=event_payload,
                                        trace_id=str(unit.trace_id),
                                        security=unit.security,
                                    )
            final_accum = get_accumulated_provenance()
        except asyncio.CancelledError as exc:
            final_accum = get_accumulated_provenance()
            execution_failure = exc
            raise
        except Exception as exc:  # graceful-degrade: execution cleanup must not mask primary error
            final_accum = get_accumulated_provenance()
            execution_failure = exc
            logger.error_exc("Stream graph '%s' failed", graph_name)
            raise
        finally:
            context_cleanup_error: Exception | None = None
            if token_ref is not None:
                try:
                    reset_current_access_token(token_ref)
                except Exception as cleanup_error:
                    context_cleanup_error = cleanup_error
                    logger.warning("Failed to reset execution token context: %s", cleanup_error)
            if accum_ref is not None:
                try:
                    reset_provenance_accumulator(accum_ref)
                except Exception as cleanup_error:
                    if context_cleanup_error is None:
                        context_cleanup_error = cleanup_error
                    logger.warning("Failed to reset provenance context: %s", cleanup_error)

            # PII Session cleanup: destroy ephemeral keys if pii_masking was active
            try:
                await _destroy_pii_session(metadata)
            except (
                Exception
            ) as cleanup_e:  # graceful-degrade: execution cleanup must not mask primary error
                logger.warning("Failed to destroy PII session in cleanup: %s", cleanup_e)

            metadata["_inner_provenance"] = final_accum

            # Always log trace — even on error
            wall_ms = int((time.monotonic() - t0) * 1000)
            terminal_failure = (
                execution_failure if execution_failure is not None else context_cleanup_error
            )
            try:
                await finalize_runtime_evidence(
                    setup=runtime_evidence,
                    failure=terminal_failure,
                    result=final_state,
                    token=execution_token,
                    tenant_id=tenant_id,
                    params=params,
                    metadata=metadata,
                    effective_user_id=effective_user_id,
                    graph_name=graph_name,
                    wall_ms=wall_ms,
                    last_user_msg=last_user_msg,
                    guard_result=guard_result,
                    execution_input=execution_input,
                    stream=True,
                    terminal_writer=self._execution_ports.terminal_writer,
                )
            finally:
                reset_execution_scope(execution_scope)
            if execution_failure is None and context_cleanup_error is not None:
                raise context_cleanup_error

        final_state = serialize_messages(final_state)

        final_state["wall_ms"] = wall_ms
        final_state["_token_usage"] = merge_token_usage(auto_tracer, final_state)

        final_payload = _payload_dict(sanitize_for_struct(final_state))
        final_payload["event_type"] = "result"

        yield make_response(
            payload=final_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )
