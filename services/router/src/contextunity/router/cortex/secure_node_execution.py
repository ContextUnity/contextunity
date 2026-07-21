"""Execution lifecycle for capability-stripped graph nodes."""

from __future__ import annotations

import asyncio
import functools
import inspect
from contextvars import Token
from typing import Protocol
from uuid import UUID, uuid4

from contextunity.core import ContextToken
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.events import BrainEvent as BrainEventType
from contextunity.router.cortex.node_observation import NodeExecutionObservation
from contextunity.router.cortex.secure_node_facade_dependencies import (
    STATE_TOP_LEVEL_KEYS,
    BrainEvent,
    get_current_access_token,
    is_json_dict,
    logger,
    perf_counter,
    reset_current_access_token,
)
from contextunity.router.cortex.secure_node_prompt import PromptIntegrityChecker
from contextunity.router.cortex.secure_node_security import (
    ExecuteWithToken,
    ResolveScopesAndPii,
)
from contextunity.router.cortex.types import GraphState, NodeFunc, StateUpdate


def _router_chronos_superstep(config: RunnableConfig) -> int:
    """Read LangGraph's reserved superstep metadata with a direct-node fallback."""
    metadata = config.get("metadata")
    if not is_json_dict(metadata):
        return 0
    raw_step = metadata.get("langgraph_step")
    if isinstance(raw_step, bool) or not isinstance(raw_step, int) or raw_step < 0:
        return 0
    return raw_step


class DispatchCustomEvent(Protocol):
    def __call__(self, event_name: str, event: dict[str, BrainEventType]) -> None: ...


class BuildNodeExecutionObservation(Protocol):
    def __call__(
        self,
        *,
        node_name: str,
        node_spec: CompilerNodeSpec,
        state: GraphState,
        token: ContextToken,
        started_at: float,
        result: StateUpdate | None,
        error: BaseException | None,
    ) -> NodeExecutionObservation: ...


class RecordNodeExecutionObservation(Protocol):
    async def __call__(
        self,
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None: ...


def build_secure_wrapper(
    *,
    node_name: str,
    node_func: NodeFunc,
    spec: CompilerNodeSpec,
    execute_with_token: ExecuteWithToken,
    resolve_scopes_and_pii: ResolveScopesAndPii,
    check_prompt_integrity: PromptIntegrityChecker,
    dispatch_custom_event: DispatchCustomEvent,
    build_node_execution_observation: BuildNodeExecutionObservation,
    record_node_execution_observation: RecordNodeExecutionObservation,
) -> NodeFunc:
    """Bind the original execution closures to one secure node."""
    _resolve_scopes_and_pii = resolve_scopes_and_pii
    _check_prompt_integrity = check_prompt_integrity

    def _prepare_execution(
        state: GraphState,
    ) -> tuple[Token[ContextToken | None], GraphState, bool]:
        """Perform pre-execution validation, provenance tracking, and context setup.

        Resolves node permissions, attenuates the context token, appends node execution and
        secret-read actions to the token's provenance log, verifies OSS prompt integrity,
        dispatches a telemetry start event, and injects the attenuated token into the state.

        Args:
            state: The current graph state.

        Returns:
            A tuple of (previous_context_token_ref, modified_state_with_attenuated_token, pii_masking_enabled).
        """
        required_scopes, actual_pii_masking, effective_tenants = _resolve_scopes_and_pii(state)
        token_ref, attenuated = execute_with_token(state, required_scopes, effective_tenants)

        from contextunity.router.core.context import append_provenance

        # Record node execution step (flat string, not full token tuple)
        append_provenance(f"node:{node_name}")

        # Record infrastructural actions: Shield secret fetches and PII masking.
        # Service provenance is determined by the PROJECT manifest, not the platform.
        metadata = state.get("metadata", {})
        project_cfg_raw = metadata.get("project_config", {})
        project_cfg = dict(project_cfg_raw) if is_json_dict(project_cfg_raw) else {}
        services_raw = project_cfg.get("services", {})
        services = services_raw if is_json_dict(services_raw) else {}
        shield_raw = services.get("shield")
        shield_on = bool(is_json_dict(shield_raw) and shield_raw.get("enabled"))
        for req in required_scopes:
            if req.startswith("shield:secrets:read:") and req.count(":") >= 3:
                if shield_on:
                    append_provenance(req)
            elif req == "privacy:anonymize":
                append_provenance("privacy:pii_applied")

        # Prompt integrity: OSS verifies HMAC; Shield mode loads prompt at execution.
        _check_prompt_integrity(state)

        try:
            dispatch_custom_event(
                "brain_event", {"event": BrainEvent(type="node_start", node=node_name)}
            )
        except RuntimeError:
            pass

        effective_state = state.copy()
        effective_state["__token__"] = attenuated

        return token_ref, effective_state, actual_pii_masking

    async def _finalize_execution(
        token_ref: Token[ContextToken | None],
        *,
        effective_state: GraphState,
        recording_token: ContextToken | None,
        started_at: float,
        result: StateUpdate | None,
        error: BaseException | None,
    ) -> None:
        """Perform post-execution cleanup, telemetry dispatch, and context restoration.

        Dispatches a telemetry completion event for the node and restores the previous
        unattenuated security context token in the contextvar.

        Args:
            token_ref: The contextvar token reference returned during context setup.
        """
        try:
            dispatch_custom_event(
                "brain_event", {"event": BrainEvent(type="node_end", node=node_name)}
            )
        except RuntimeError:
            pass
        reset_current_access_token(token_ref)
        if recording_token is None:
            return
        from contextunity.router.core.config.main import get_core_config

        if not get_core_config().memory.synapse_post_node_recording_enabled:
            return
        try:
            observation = build_node_execution_observation(
                node_name=node_name,
                node_spec=spec,
                state=effective_state,
                token=recording_token,
                started_at=started_at,
                result=result,
                error=error,
            )
        except Exception as exc:
            # A failed record already writes DLQ-0 inside the recorder; a
            # failed *build* must leave the same replayable trace, with
            # whatever attribution is known at this point.
            from contextunity.core.faults import fault_event

            from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event

            event = fault_event(
                exc,
                event_type="router.node.observation_build_failed",
                error_code="synapse.observation_build_failed",
                node_id=node_name,
                retryable=False,
                provenance=["router.secure_node"],
                service="ContextRouter",
                component="secure_node",
                phase=2,
                metadata={"source": "router.secure_node", "node_name": node_name},
            )
            await write_router_dlq_event(event)
            logger.warning(
                "Post-node observation build failed without masking node result: node=%s error=%s",
                node_name,
                exc.__class__.__name__,
            )
            return
        try:
            await record_node_execution_observation(observation, access_token=recording_token)
        except Exception as exc:
            # The recorder handles its own failures (including DLQ-0 fallback);
            # reaching here means the DLQ path itself broke — log and move on,
            # the node result must never be masked by observation plumbing.
            logger.warning(
                "Post-node observation failed without masking node result: node=%s error=%s",
                node_name,
                exc.__class__.__name__,
            )

    @functools.wraps(node_func)
    async def secure_wrapper(
        state: GraphState,
        config: RunnableConfig,
    ) -> StateUpdate:
        """Execute the wrapped node within an isolated, capability-stripped context.

        Args:
            state: The incoming graph state.
            config: Execution configuration dict for LangChain/LangGraph.

        Returns:
            The update dictionary or object returned by the wrapped node function.
        """
        recording_token = get_current_access_token()
        started_at = perf_counter()
        token_ref, effective_state, actual_pii = _prepare_execution(state)
        result: StateUpdate | None = None
        error: BaseException | None = None
        dag_attempt_id: UUID | None = None
        dag_attempt_context_token: Token[UUID | None] | None = None

        try:
            # ── Execute inner node ────────────────────────────────────
            from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
                get_active_router_censor,
                get_active_router_chronos,
                get_active_run_recorder,
                reset_active_secured_node_attempt,
                set_active_secured_node_attempt,
                task_dag_lifecycle_enabled,
            )

            chronos = get_active_router_chronos()
            recorder = get_active_run_recorder()
            if chronos is not None:
                cycle_id = chronos.begin_graph_cycle(superstep=_router_chronos_superstep(config))
                if cycle_id is not None:
                    if recorder is None:
                        raise RuntimeError("RouterChronos requires an active run recorder")
                    recorder.record_graph_cycle(cycle_id=cycle_id)
                chronos.begin_node_attempt()
            if task_dag_lifecycle_enabled():
                if recorder is None:
                    raise RuntimeError("Task-DAG lifecycle requires an active run recorder")
                dag_attempt_id = uuid4()
                recorder.record_node_start(dag_attempt_id, node_name=node_name)
                dag_attempt_context_token = set_active_secured_node_attempt(dag_attempt_id)
            from contextunity.router.cortex.router_censor_runtime import (
                RouterCensorRetryRequested,
            )
            from contextunity.router.cortex.task_dag_runtime import append_fanout_contribution

            while True:
                attempt_started_at = perf_counter()
                try:
                    raw_result = node_func(effective_state, config)
                    result = await raw_result if inspect.isawaitable(raw_result) else raw_result
                    result = await append_fanout_contribution(
                        state=effective_state,
                        node_name=node_name,
                        update=result,
                        attempt_id=dag_attempt_id,
                    )
                except BaseException as node_error:
                    if isinstance(node_error, asyncio.CancelledError):
                        raise
                    failed_attempt_id = dag_attempt_id
                    if dag_attempt_id is not None and recorder is not None:
                        recorder.record_node_end(
                            dag_attempt_id,
                            status="failed",
                            duration_ms=max(
                                0,
                                int((perf_counter() - attempt_started_at) * 1000),
                            ),
                        )
                        dag_attempt_id = None
                    if dag_attempt_context_token is not None:
                        reset_active_secured_node_attempt(dag_attempt_context_token)
                        dag_attempt_context_token = None
                    censor = get_active_router_censor()
                    if censor is None:
                        raise
                    verdict = await censor.evaluate(
                        state=effective_state,
                        node_name=node_name,
                        result={},
                        node_failed=True,
                        node_attempt_id=failed_attempt_id,
                    )
                    try:
                        censor.enforce(verdict)
                    except RouterCensorRetryRequested:
                        if recorder is None:
                            raise RuntimeError(
                                "RouterCensor retry requires an active run recorder"
                            ) from node_error
                        if chronos is not None:
                            chronos.begin_node_attempt()
                        dag_attempt_id = uuid4()
                        recorder.record_node_start(dag_attempt_id, node_name=node_name)
                        dag_attempt_context_token = set_active_secured_node_attempt(dag_attempt_id)
                        continue
                    raise

                completed_attempt_id = dag_attempt_id
                if dag_attempt_id is not None and recorder is not None:
                    recorder.record_node_end(
                        dag_attempt_id,
                        status="succeeded",
                        duration_ms=max(0, int((perf_counter() - attempt_started_at) * 1000)),
                    )
                    dag_attempt_id = None
                if dag_attempt_context_token is not None:
                    reset_active_secured_node_attempt(dag_attempt_context_token)
                    dag_attempt_context_token = None

                censor = get_active_router_censor()
                if censor is None:
                    break
                verdict = await censor.evaluate(
                    state=effective_state,
                    node_name=node_name,
                    result=result,
                    node_attempt_id=completed_attempt_id,
                )
                censor.enforce(verdict)
                break

            # ── PII bypass enforcement ────────────────────────────────
            if actual_pii:
                leaked_keys = (
                    set(result.keys())
                    - STATE_TOP_LEVEL_KEYS
                    - {
                        "dynamic",
                        "_token_usage",
                        "_start_ts",
                        "_raw_output",
                        "components",
                        "structured_output",
                        "__token__",
                    }
                )
                if leaked_keys:
                    logger.warning(
                        (
                            "PII_BYPASS Node '%s': keys %s written to root state, "
                            "bypassing PII deanonymization. Use state_routing."
                            "write_state_output() to write via dynamic bucket."
                        ),
                        node_name,
                        leaked_keys,
                    )

            return result
        except BaseException as exc:
            error = exc
            raise
        finally:
            if dag_attempt_id is not None:
                from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
                    get_active_run_recorder,
                )

                recorder = get_active_run_recorder()
                if recorder is not None:
                    status = (
                        "succeeded"
                        if error is None
                        else "cancelled"
                        if isinstance(error, asyncio.CancelledError)
                        else "failed"
                    )
                    recorder.record_node_end(
                        dag_attempt_id,
                        status=status,
                        duration_ms=max(0, int((perf_counter() - started_at) * 1000)),
                    )
            if dag_attempt_context_token is not None:
                from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
                    reset_active_secured_node_attempt,
                )

                reset_active_secured_node_attempt(dag_attempt_context_token)
            await _finalize_execution(
                token_ref,
                effective_state=effective_state,
                recording_token=recording_token,
                started_at=started_at,
                result=result,
                error=error,
            )

    return secure_wrapper


__all__ = ["build_secure_wrapper"]
