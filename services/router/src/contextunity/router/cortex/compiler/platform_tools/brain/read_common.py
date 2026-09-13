"""Shared raw-content-free evidence and exact-key helpers for Brain reads."""

from __future__ import annotations

import json
from typing import Literal

from contextunity.core.faults import FaultClass
from contextunity.core.sdk.types import GraphFirstRetrievalExplanationWire
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonPrimitive, is_json_dict
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.brain_reads import (
    BrainReadEvidenceUnavailableError,
    BrainReadExecution,
    BrainReadRequest,
    CellSearchRead,
    MemoryRead,
)
from contextunity.router.cortex.brain_reads.graph_first_evidence import GraphFirstBrainReadEvidence
from contextunity.router.cortex.types import GraphState
from contextunity.router.cortex.udb_reporter import report_brain_read_fault_evidence
from contextunity.router.modules.observability.run_evidence import BrainReadEvidence, FaultRef
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
    get_active_runtime_evidence_identity,
    get_active_secured_node_attempt,
)

from .schemas import BrainMemoryReadConfig, BrainSynapseQueryConfig

_MEMORY_FACT_CELL_KINDS = frozenset({"fact", "preference", "entity"})


def run_constraint(state: GraphState) -> str:
    trace_id = state.get("trace_id")
    return f"run:{trace_id}" if trace_id else "run:unbound"


def execution_fields(execution: BrainReadExecution) -> JsonDict:
    request = execution.request
    return {
        "brain_read_outcome": execution.outcome,
        "brain_read_degraded": execution.degraded,
        "brain_read_requested_depth": request.requested_depth,
        "brain_read_effective_depth": request.effective_depth,
        "brain_read_queue_wait_ms": max(0, int(execution.queue_wait_ms)),
        "brain_read_duration_ms": max(0, int(execution.duration_ms)),
    }


def _attempt_scoped_fault_ref(fault_ref: FaultRef) -> FaultRef:
    if fault_ref.attempt_id is not None:
        return fault_ref
    return FaultRef(
        ref_id=fault_ref.ref_id,
        case_ref_id=fault_ref.case_ref_id,
        attempt_id=get_active_secured_node_attempt(),
    )


def record_brain_read(
    execution: BrainReadExecution,
    *,
    fault_ref: FaultRef | None = None,
    retryable: bool = False,
) -> None:
    if not execution.controlled:
        return
    recorder = get_active_run_recorder()
    if recorder is None:
        return
    if execution.degraded and fault_ref is None:
        raise BrainReadEvidenceUnavailableError(
            message="Brain-read degradation evidence could not be durably recorded"
        )
    if fault_ref is not None:
        fault_ref = _attempt_scoped_fault_ref(fault_ref)
        recorder.record_fault(fault_ref=fault_ref)
    recorder.record_brain_read(
        BrainReadEvidence(
            query_kind=(
                "cell_search"
                if isinstance(execution.request, CellSearchRead)
                else "memory_read"
                if isinstance(execution.request, MemoryRead)
                else "synapse_query"
            ),
            requested_depth=execution.request.requested_depth,
            effective_depth=execution.request.effective_depth,
            outcome=execution.outcome,
            degraded=execution.degraded,
            queue_wait_ms=max(0, int(execution.queue_wait_ms)),
            duration_ms=max(0, int(execution.duration_ms)),
            retryable=retryable,
            fault_ref=fault_ref,
        )
    )


def record_graph_first_read(
    request: MemoryRead,
    *,
    outcome: Literal[
        "executed",
        "coalesced",
        "cache_hit",
        "no_evidence",
        "queue_full",
        "deadline_exceeded",
        "brain_unavailable",
        "policy_fault",
    ],
    degraded: bool,
    queue_wait_ms: int,
    duration_ms: int,
    retryable: bool,
    explanation: GraphFirstRetrievalExplanationWire,
    fault_ref: FaultRef | None = None,
) -> None:
    """Record the one closed v7 graph-first decision for a Router read."""
    recorder = get_active_run_recorder()
    if recorder is None:
        return
    if fault_ref is not None:
        fault_ref = _attempt_scoped_fault_ref(fault_ref)
        recorder.record_fault(fault_ref=fault_ref)
    recorder.record_brain_read(
        GraphFirstBrainReadEvidence(
            query_kind="graph_first",
            requested_depth=request.requested_depth,
            effective_depth=request.effective_depth,
            outcome=outcome,
            degraded=degraded,
            queue_wait_ms=max(0, queue_wait_ms),
            duration_ms=max(0, duration_ms),
            retryable=retryable,
            fault_ref=fault_ref,
            retrieval_explanation=explanation,
        )
    )


def record_brain_read_failure(
    request: BrainReadRequest,
    *,
    outcome: Literal["queue_full", "deadline_exceeded", "brain_unavailable"],
    fault_ref: FaultRef,
    retryable: bool,
) -> None:
    if outcome not in ("queue_full", "deadline_exceeded", "brain_unavailable"):
        raise ValueError("unsupported Brain-read failure outcome")
    recorder = get_active_run_recorder()
    if recorder is None:
        return
    fault_ref = _attempt_scoped_fault_ref(fault_ref)
    recorder.record_fault(fault_ref=fault_ref)
    recorder.record_brain_read(
        BrainReadEvidence(
            query_kind=(
                "cell_search"
                if isinstance(request, CellSearchRead)
                else "memory_read"
                if isinstance(request, MemoryRead)
                else "synapse_query"
            ),
            requested_depth=request.requested_depth,
            effective_depth=request.effective_depth,
            outcome=outcome,
            degraded=False,
            queue_wait_ms=0,
            duration_ms=0,
            retryable=retryable,
            fault_ref=fault_ref,
        )
    )


def record_brain_read_policy_fault(request: BrainReadRequest) -> None:
    """Record a bounded non-retryable policy reject without creating a UDB occurrence."""
    recorder = get_active_run_recorder()
    if recorder is None:
        return
    recorder.record_brain_read(
        BrainReadEvidence(
            query_kind=(
                "cell_search"
                if isinstance(request, CellSearchRead)
                else "memory_read"
                if isinstance(request, MemoryRead)
                else "synapse_query"
            ),
            requested_depth=request.requested_depth,
            effective_depth=request.effective_depth,
            outcome="policy_fault",
            degraded=False,
            queue_wait_ms=0,
            duration_ms=0,
            retryable=False,
            fault_ref=None,
        )
    )


async def report_brain_read_outcome(
    *,
    tenant_id: str,
    query_kind: str,
    fault_code: str,
    fault_class: FaultClass,
    state: GraphState,
) -> FaultRef:
    identity = get_active_runtime_evidence_identity()
    fault_ref = await report_brain_read_fault_evidence(
        tenant_id=tenant_id,
        query_kind=query_kind,
        fault_code=fault_code,
        fault_class=fault_class,
        trace_id=state.get("trace_id"),
        graph_run_id=identity.run_id if identity is not None else None,
        node_id=state.get("_last_node"),
        secured_attempt_id=get_active_secured_node_attempt(),
    )
    if fault_ref is None:
        raise BrainReadEvidenceUnavailableError(
            message="Brain-read negative evidence could not be durably recorded"
        )
    return fault_ref


def _memory_fact_cell_kind(cell: ContextUnitPayload) -> str | None:
    kind = cell.get("cell_kind")
    if isinstance(kind, str) and kind:
        return kind
    meta = cell.get("metadata")
    if is_json_dict(meta):
        nested = meta.get("cell_kind")
        if isinstance(nested, str) and nested:
            return nested
    return None


def cells_to_fact_map(cells: list[ContextUnitPayload]) -> JsonDict:
    """Map BrainCell facts to the key/value dict consumed by memory injection."""
    facts: JsonDict = {}
    for cell in cells:
        kind = _memory_fact_cell_kind(cell)
        if kind is not None and kind not in _MEMORY_FACT_CELL_KINDS:
            continue
        meta = cell.get("metadata")
        if is_json_dict(meta):
            key = meta.get("fact_key")
            value = meta.get("fact_value")
            if key is not None:
                facts[str(key)] = str(value) if value is not None else ""
                continue
        # Memory injection must not turn canonical Cell content into Router facts.
        # Only the explicitly projected metadata contract may enter the fact map.
        continue
    return facts


async def emit_memory_injection_failed(
    exc: BaseException, *, tenant_id: str, component: str
) -> None:
    """Dispatch a typed ``memory_injection_failed`` event with the shared
    DebugBus-ready envelope shape (``contextunity.core.faults.fault_event``)
    and mirror it into Router DLQ-0 for replay while Event Journal is still
    a later-phase target.
    """
    from contextunity.core.faults import fault_event

    from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event

    event = fault_event(
        exc,
        event_type="memory_injection_failed",
        error_code="memory_injection.brain_call_failed",
        tenant_id=tenant_id,
        service="ContextRouter",
        component=component,
    )
    try:
        dispatch_custom_event("memory_injection_failed", event)
    except RuntimeError:
        pass
    await write_router_dlq_event(event)


def structured_cache_key(*parts: JsonPrimitive) -> str:
    """Serialize cache-key parts as a JSON array (stable, separator-safe).

    Prefer this over ``"|".join(...)`` so IDs/scopes that contain ``|``
    (or values that stringify to ``"None"``) cannot collide.
    """
    return json.dumps(list(parts), separators=(",", ":"), sort_keys=False)


def memory_read_cache_key(tenant_id: str, user_id: str, config: BrainMemoryReadConfig) -> str:
    return structured_cache_key(
        tenant_id,
        user_id,
        config.include_facts,
        config.include_conversation_history,
        config.last_n,
        config.facts_limit,
        config.search_depth,
        config.scope_path,
        config.memory_scope,
    )


def synapse_query_cache_key(tenant_id: str, config: BrainSynapseQueryConfig) -> str:
    return structured_cache_key(
        tenant_id,
        config.action_type,
        config.agent_id,
        config.node_role,
        config.status,
        config.scope_path,
        config.min_q,
        config.limit,
    )
