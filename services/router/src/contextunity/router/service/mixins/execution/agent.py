"""ExecuteAgent and StreamAgent mixin."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError

from contextunity.router.core.context import (
    get_accumulated_provenance,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.modules.observability import (
    get_langfuse_trace_id,
    get_langfuse_trace_url,
    trace_context,
)
from contextunity.router.service.decorators import grpc_error_handler, grpc_stream_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.security import sanitize_for_struct, validate_dispatcher_access
from contextunity.router.service.shield_check import check_user_input

from .helpers import (
    _resolve_tenant_id,
    build_execution_token,
    extract_last_user_msg,
    log_execution_trace,
    merge_token_usage,
    prepare_execution,
    resolve_graph,
    serialize_messages,
)
from .types import ProjectGraphMap, TenantConfigMap

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

logger = get_contextunit_logger(__name__)


class AgentExecutionMixin:
    _project_graphs: ProjectGraphMap
    _project_configs: TenantConfigMap

    @grpc_error_handler
    async def ExecuteAgent(self, request, context):
        """Execute a specific named agent/graph.

        Request payload: ExecuteAgentPayload (agent_id, input, config).
        Tenant/user identity comes exclusively from ContextToken.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteAgentPayload(**unit.payload)
        except Exception as e:
            raise ConfigurationError(f"Invalid agent payload: {e}") from e

        token = validate_dispatcher_access(unit, context)
        tenant_id = _resolve_tenant_id(token)

        graph_name, graph = resolve_graph(params.agent_id, tenant_id, self._project_graphs)

        # Extract user input for Shield
        last_user_msg = extract_last_user_msg(params.input)
        guard_result = None
        metadata = {}

        if last_user_msg:
            guard_result = await check_user_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=tenant_id,
            )
            if guard_result.blocked:
                raise SecurityError(f"Shield blocked input: {guard_result.reason}")

        execution_input, metadata, effective_user_id, callbacks, auto_tracer, langfuse_ctx = (
            prepare_execution(
                params,
                tenant_id,
                token,
                self._project_configs,
            )
        )

        langfuse_trace_id = ""
        langfuse_trace_url = ""
        t0 = time.monotonic()
        result = {}
        graph_error = ""

        # Augment token with PII permissions and shield secrets so SecureTool checks pass
        execution_token = build_execution_token(
            token,
            project_config=metadata.get("project_config"),
            agent_id=params.agent_id,
            platform=str(metadata.get("platform", "grpc")),
        )
        token_ref = set_current_access_token(execution_token)
        accum_ref = init_provenance_accumulator()
        final_accum = []
        try:
            with trace_context(
                session_id=str(metadata.get("session_id", "")),
                platform=str(metadata.get("platform", "grpc")),
                name=f"agent:{graph_name}",
                user_id=effective_user_id,
                trace_id=str(unit.trace_id),
                trace_input=execution_input,
                trace_metadata=metadata,
                tenant_id=tenant_id,
                langfuse_ctx=langfuse_ctx,
            ):
                langfuse_trace_id = get_langfuse_trace_id()
                langfuse_trace_url = get_langfuse_trace_url(langfuse_ctx=langfuse_ctx)

                if langfuse_trace_id:
                    metadata["langfuse_trace_id"] = langfuse_trace_id
                    metadata["langfuse_trace_url"] = langfuse_trace_url

                execution_input["metadata"] = metadata

                run_config: RunnableConfig = {
                    **(params.config or {}),
                    "callbacks": callbacks,
                }
                result = await graph.ainvoke(execution_input, config=run_config)

            result = serialize_messages(result) if isinstance(result, dict) else result
            final_accum = get_accumulated_provenance()
        except Exception as exc:
            final_accum = get_accumulated_provenance()
            graph_error = str(exc)
            logger.error_exc("Graph '%s' failed", graph_name)
            raise
        finally:
            reset_current_access_token(token_ref)
            reset_provenance_accumulator(accum_ref)

            # PII Session cleanup: destroy ephemeral keys if pii_masking was active
            try:
                any_pii = False
                project_cfg = metadata.get("project_config", {})
                if isinstance(project_cfg, dict):
                    nodes = project_cfg.get("nodes", [])
                    if isinstance(nodes, list):
                        for n_cfg in nodes:
                            if isinstance(n_cfg, dict) and n_cfg.get("pii_masking"):
                                any_pii = True
                                break
                if any_pii:
                    from contextunity.router.cortex.utils.pii import PiiSession

                    session_id = str(metadata.get("session_id", "default"))
                    pii_session = PiiSession(session_id)
                    pii_session.destroy()
            except Exception as cleanup_e:
                logger.warning("Failed to destroy PII session in cleanup: %s", cleanup_e)

            # Pass the aggregated inner provenances out to trace logger
            metadata["_inner_provenance"] = final_accum

            # Always log trace — even on error (partial trace is better than no trace)
            wall_ms = int((time.monotonic() - t0) * 1000)
            await log_execution_trace(
                auto_tracer=auto_tracer,
                result=result if isinstance(result, dict) else {},
                token=execution_token,
                tenant_id=tenant_id,
                params=params,
                metadata=metadata,
                effective_user_id=getattr(execution_token, "user_id", None) or effective_user_id,
                graph_name=graph_name,
                wall_ms=wall_ms,
                last_user_msg=last_user_msg,
                guard_result=guard_result,
                execution_input=execution_input,
                error=graph_error,
            )
            from contextunity.router.modules.observability import flush as langfuse_flush

            langfuse_flush(langfuse_ctx)

        wall_ms = int((time.monotonic() - t0) * 1000)

        if isinstance(result, dict):
            if langfuse_trace_id:
                result["langfuse_trace_id"] = langfuse_trace_id
                result["langfuse_trace_url"] = langfuse_trace_url
            result["wall_ms"] = wall_ms
            result = sanitize_for_struct(result)

        def _to_dict(obj: object) -> dict[str, object]:
            return {str(k): v for k, v in obj.items()} if isinstance(obj, dict) else {"output": obj}

        final_payload = _to_dict(result)

        return make_response(
            payload=final_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    @grpc_stream_error_handler
    async def StreamAgent(self, request, context):
        """Stream agent/graph execution with real-time progress events.

        Yields ContextUnit events:
          - event_type="progress": {node, step} for each completed node
          - event_type="result":   full graph state (same as ExecuteAgent response)

        Token usage on the final ``result`` event
        ----------------------------------------
        Project UIs read ``_token_usage`` from this payload. It is computed the
        same way as Brain trace logging: ``merge_token_usage(auto_tracer, result)``.

        **Two inputs (one published dict):**

        1. **Graph state** — nodes merge cumulative usage into ``_token_usage``
           (e.g. ``acc_tokens`` in SQL / visualizer). ``astream_events`` copies the
           latest node output into ``final_state`` on each ``on_chain_end``.

        2. **LangChain callbacks** — ``BrainAutoTracer`` on ``run_config["callbacks"]``;
           ``model_telemetry`` ends with ``on_llm_end`` so spans carry tokens/cost.
           ``merge_token_usage`` takes the per-field max of (1) and tracer totals.

        **Historical bug (commit ``2d366484``):** the stream path assigned
        ``final_state["_token_usage"]`` from a separate sum of custom
        ``brain_event`` ``llm_end`` payloads. Nothing in this codebase emits those
        events for model calls today, so that sum was usually zero and **erased**
        (1) while ``wall_ms`` still showed — tokens disappeared in streamed clients.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteAgentPayload(**unit.payload)
        except Exception as e:
            raise ConfigurationError(f"Invalid agent payload: {e}") from e

        token = validate_dispatcher_access(unit, context)
        tenant_id = _resolve_tenant_id(token)

        graph_name, graph = resolve_graph(params.agent_id, tenant_id, self._project_graphs)

        # Extract user input for Shield
        last_user_msg = extract_last_user_msg(params.input)
        guard_result = None
        metadata = {}

        if last_user_msg:
            guard_result = await check_user_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=tenant_id,
            )
            if guard_result.blocked:
                raise SecurityError(f"Shield blocked input: {guard_result.reason}")

        execution_input, metadata, effective_user_id, callbacks, auto_tracer, langfuse_ctx = (
            prepare_execution(
                params,
                tenant_id,
                token,
                self._project_configs,
            )
        )

        langfuse_trace_id = ""
        langfuse_trace_url = ""
        t0 = time.monotonic()
        graph_error = ""

        # Augment token with PII permissions and shield secrets so SecureTool checks pass
        execution_token = build_execution_token(
            token,
            project_config=metadata.get("project_config"),
            agent_id=params.agent_id,
            platform=str(metadata.get("platform", "grpc")),
        )
        token_ref = set_current_access_token(execution_token)
        accum_ref = init_provenance_accumulator()
        final_state = {}
        final_accum = []
        try:
            with trace_context(
                session_id=str(metadata.get("session_id", "")),
                platform=str(metadata.get("platform", "grpc")),
                name=f"agent:{graph_name}:stream",
                user_id=effective_user_id,
                trace_id=str(unit.trace_id),
                trace_input=execution_input,
                trace_metadata=metadata,
                tenant_id=tenant_id,
                langfuse_ctx=langfuse_ctx,
            ):
                langfuse_trace_id = get_langfuse_trace_id()
                langfuse_trace_url = get_langfuse_trace_url(langfuse_ctx=langfuse_ctx)

                if langfuse_trace_id:
                    metadata["langfuse_trace_id"] = langfuse_trace_id
                    metadata["langfuse_trace_url"] = langfuse_trace_url

                execution_input["metadata"] = metadata

                run_config: RunnableConfig = {
                    **(params.config or {}),
                    "callbacks": callbacks,
                }

                # astream_events: lifecycle visibility per node
                graph_nodes = set(graph.nodes.keys()) if hasattr(graph, "nodes") else set()
                async for event in graph.astream_events(
                    execution_input, config=run_config, version="v2"
                ):
                    kind = event.get("event", "")
                    name = event.get("name", "")

                    if kind == "on_custom_event" and name == "brain_event":
                        brain_event = event.get("data", {}).get("event")
                        if brain_event:
                            from dataclasses import asdict

                            def _to_dict(obj: object) -> dict[str, object]:
                                return (
                                    {str(k): v for k, v in obj.items()}
                                    if isinstance(obj, dict)
                                    else {"output": obj}
                                )

                            yield make_response(
                                payload=_to_dict(
                                    sanitize_for_struct(
                                        {"event_type": "brain_event", "event": asdict(brain_event)}
                                    )
                                ),
                                trace_id=str(unit.trace_id),
                                security=unit.security,
                            )
                        continue

                    if name not in graph_nodes:
                        continue

                    if kind == "on_chain_start":

                        def _to_dict(obj: object) -> dict[str, object]:
                            return (
                                {str(k): v for k, v in obj.items()}
                                if isinstance(obj, dict)
                                else {"output": obj}
                            )

                        delta_payload = _to_dict(event.get("data", {}).get("input", {}))
                        delta_payload["event_type"] = "progress"
                        delta_payload["node"] = name
                        yield make_response(
                            payload=delta_payload,
                            trace_id=str(unit.trace_id),
                            security=unit.security,
                        )
                    elif kind == "on_chain_end":
                        output = event.get("data", {}).get("output", {})
                        if isinstance(output, dict):
                            final_state.update(output)
                            new_steps = output.get("_steps", [])
                            if new_steps:

                                def _to_dict(obj: object) -> dict[str, object]:
                                    return (
                                        {str(k): v for k, v in obj.items()}
                                        if isinstance(obj, dict)
                                        else {"output": obj}
                                    )

                                event_payload = _to_dict(new_steps[-1])
                                event_payload["event_type"] = "progress"
                                event_payload["node"] = name
                                event_payload["step"] = new_steps[-1]

                                yield make_response(
                                    payload=event_payload,
                                    trace_id=str(unit.trace_id),
                                    security=unit.security,
                                )
            final_accum = get_accumulated_provenance()
        except Exception as exc:
            final_accum = get_accumulated_provenance()
            graph_error = str(exc)
            logger.error_exc("Stream graph '%s' failed", graph_name)
            raise
        finally:
            reset_current_access_token(token_ref)
            reset_provenance_accumulator(accum_ref)

            # PII Session cleanup: destroy ephemeral keys if pii_masking was active
            try:
                any_pii = False
                project_cfg = metadata.get("project_config", {})
                if isinstance(project_cfg, dict):
                    nodes = project_cfg.get("nodes", [])
                    if isinstance(nodes, list):
                        for n_cfg in nodes:
                            if isinstance(n_cfg, dict) and n_cfg.get("pii_masking"):
                                any_pii = True
                                break
                if any_pii:
                    from contextunity.router.cortex.utils.pii import PiiSession

                    session_id = str(metadata.get("session_id", "default"))
                    pii_session = PiiSession(session_id)
                    pii_session.destroy()
            except Exception as cleanup_e:
                logger.warning("Failed to destroy PII session in cleanup: %s", cleanup_e)

            metadata["_inner_provenance"] = final_accum

            # Always log trace — even on error
            wall_ms = int((time.monotonic() - t0) * 1000)
            await log_execution_trace(
                auto_tracer=auto_tracer,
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
                error=graph_error,
            )
            from contextunity.router.modules.observability import flush as langfuse_flush

            langfuse_flush(langfuse_ctx)

        final_state = serialize_messages(final_state)

        if isinstance(final_state, dict):
            if langfuse_trace_id:
                final_state["langfuse_trace_id"] = langfuse_trace_id
                final_state["langfuse_trace_url"] = langfuse_trace_url
            final_state["wall_ms"] = wall_ms
            final_state["_token_usage"] = merge_token_usage(auto_tracer, final_state)
            final_state = sanitize_for_struct(final_state)

        def _to_dict(obj: object) -> dict[str, object]:
            return {str(k): v for k, v in obj.items()} if isinstance(obj, dict) else {"output": obj}

        final_payload = _to_dict(final_state)
        final_payload["event_type"] = "result"

        yield make_response(
            payload=final_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )
