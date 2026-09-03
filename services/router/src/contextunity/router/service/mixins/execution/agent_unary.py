"""Unary ExecuteAgent implementation."""

from __future__ import annotations

import asyncio
import time
from contextlib import nullcontext
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from grpc.aio import ServicerContext

from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.payloads import ExecuteAgentPayload

from .agent_facade_dependencies import (
    _destroy_pii_session,
    _payload_dict,
    _resolve_tenant_id,
    build_execution_token,
    build_run_config,
    check_user_input,
    extract_last_user_msg,
    get_accumulated_provenance,
    init_provenance_accumulator,
    is_json_dict,
    make_response,
    parse_unit,
    prepare_execution,
    reset_current_access_token,
    reset_provenance_accumulator,
    resolve_recursion_limit,
    sanitize_for_struct,
    serialize_messages,
    set_current_access_token,
)
from .runtime_evidence_finalizer import finalize_runtime_evidence
from .runtime_evidence_setup import setup_runtime_evidence
from .runtime_scope import reset_execution_scope, setup_execution_scope
from .types import ExecutionMetadata, GraphResult, ProjectConfigMap, ProjectGraphMap

if TYPE_CHECKING:
    from contextunity.router.service.execution_ports import DispatcherExecutionPorts

logger = get_contextunit_logger("contextunity.router.service.mixins.execution.agent")

ContextUnit = contextunit_pb2.ContextUnit


class UnaryAgentExecutionMixin:
    """Mixin providing unary ``ExecuteAgent`` execution."""

    _project_graphs: ProjectGraphMap
    _project_configs: ProjectConfigMap
    _execution_ports: DispatcherExecutionPorts

    @grpc_error_handler
    async def ExecuteAgent(
        self, request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]
    ) -> ContextUnit:
        """Execute a specific named agent/graph (unary RPC).

        Validates access, runs Shield input check, invokes the graph,
        and returns the serialized result with trace metadata.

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
        result: GraphResult = {}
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
        execution_input["metadata"] = metadata

        token_ref = None
        accum_ref = None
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
                from contextunity.router.service.mixins.execution.helpers import invoke_graph

                result_raw = await invoke_graph(
                    graph,
                    execution_input,
                    run_config=run_config,
                )
                if is_json_dict(result_raw):
                    normalized_result: GraphResult = dict(result_raw)
                    result = serialize_messages(normalized_result)
                else:
                    result = {}

            final_accum = get_accumulated_provenance()
        except asyncio.CancelledError as exc:
            final_accum = get_accumulated_provenance()
            execution_failure = exc
            raise
        except Exception as exc:  # graceful-degrade: execution cleanup must not mask primary error
            final_accum = get_accumulated_provenance()
            execution_failure = exc
            logger.error_exc("Graph '%s' failed", graph_name)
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

            # Pass the aggregated inner provenances out to trace logger
            metadata["_inner_provenance"] = final_accum

            # Always log trace — even on error (partial trace is better than no trace)
            wall_ms = int((time.monotonic() - t0) * 1000)
            terminal_failure = (
                execution_failure if execution_failure is not None else context_cleanup_error
            )
            try:
                await finalize_runtime_evidence(
                    setup=runtime_evidence,
                    failure=terminal_failure,
                    result=result,
                    token=execution_token,
                    tenant_id=tenant_id,
                    params=params,
                    metadata=metadata,
                    effective_user_id=getattr(execution_token, "user_id", None)
                    or effective_user_id,
                    graph_name=graph_name,
                    wall_ms=wall_ms,
                    last_user_msg=last_user_msg,
                    guard_result=guard_result,
                    execution_input=execution_input,
                    terminal_writer=self._execution_ports.terminal_writer,
                )
            finally:
                reset_execution_scope(execution_scope)
            if execution_failure is None and context_cleanup_error is not None:
                raise context_cleanup_error

        wall_ms = int((time.monotonic() - t0) * 1000)

        result["wall_ms"] = wall_ms

        return make_response(
            payload=_payload_dict(sanitize_for_struct(result)),
            trace_id=str(unit.trace_id),
            security=unit.security,
        )


__all__ = ["UnaryAgentExecutionMixin"]
