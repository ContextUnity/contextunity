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

            # Phase 1.6: Destroy Zero Proxy Session if pii_masking was active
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
                    from contextunity.router.modules.tools.privacy_tools import cleanup_zero_session

                    await cleanup_zero_session(str(metadata.get("session_id", "default")))
            except Exception as cleanup_e:
                _details = getattr(cleanup_e, "details", lambda: None)() or str(cleanup_e)
                logger.warning("Failed to destroy zero session in cleanup: %s", _details)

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
                token_usage_accum = {"input_tokens": 0, "output_tokens": 0, "total_cost": 0.0}
                async for event in graph.astream_events(
                    execution_input, config=run_config, version="v2"
                ):
                    kind = event.get("event", "")
                    name = event.get("name", "")

                    if kind == "on_custom_event" and name == "brain_event":
                        brain_event = event.get("data", {}).get("event")
                        if brain_event:
                            from dataclasses import asdict

                            # Accumulate token usage from llm_end events
                            if brain_event.type == "llm_end" and brain_event.data:
                                in_t = brain_event.data.get("input_tokens", 0)
                                out_t = brain_event.data.get("output_tokens", 0)
                                cost = brain_event.data.get("total_cost", 0.0)
                                token_usage_accum["input_tokens"] += in_t
                                token_usage_accum["output_tokens"] += out_t
                                token_usage_accum["total_cost"] += cost
                                logger.debug(
                                    "Token accum: node=%s +%d/%d (cost=%.4f) → total=%d/%d",
                                    brain_event.node,
                                    in_t,
                                    out_t,
                                    cost,
                                    token_usage_accum["input_tokens"],
                                    token_usage_accum["output_tokens"],
                                )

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

            # Phase 1.6: Destroy Zero Proxy Session if pii_masking was active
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
                    from contextunity.router.modules.tools.privacy_tools import cleanup_zero_session

                    await cleanup_zero_session(str(metadata.get("session_id", "default")))
            except Exception as cleanup_e:
                _details = getattr(cleanup_e, "details", lambda: None)() or str(cleanup_e)
                logger.warning("Failed to destroy zero session in cleanup: %s", _details)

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
            final_state["_token_usage"] = token_usage_accum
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
