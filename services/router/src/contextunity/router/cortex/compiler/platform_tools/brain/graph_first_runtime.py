"""Closed evidence lifecycle for one Router C0-on graph-first read."""

from __future__ import annotations

from typing import Literal

from contextunity.core.faults import FaultClass
from contextunity.core.sdk.types import GraphFirstRetrievalExplanationWire

from contextunity.router.cortex.brain_reads import BrainReadExecution, MemoryRead
from contextunity.router.cortex.types import GraphState

from .read_common import record_graph_first_read, report_brain_read_outcome


def _degraded_explanation(
    explanation: GraphFirstRetrievalExplanationWire | None = None,
) -> GraphFirstRetrievalExplanationWire:
    """Return the content-free closed explanation used for failed graph reads."""
    return GraphFirstRetrievalExplanationWire(
        outcome="degraded",
        source=explanation.source if explanation is not None else "graph",
        fallback=explanation.fallback if explanation is not None else "none",
        matched_ref_count=explanation.matched_ref_count if explanation is not None else 0,
    )


def record_graph_first_gate_off(request: MemoryRead) -> None:
    """Record a terminal policy reject without reporting a normal UDB fault."""
    record_graph_first_read(
        request,
        outcome="policy_fault",
        degraded=False,
        queue_wait_ms=0,
        duration_ms=0,
        retryable=False,
        explanation=_degraded_explanation(),
    )


async def record_graph_first_failure(
    *,
    request: MemoryRead,
    state: GraphState,
    tenant_id: str,
    fault_code: str,
    fault_class: FaultClass,
    outcome: Literal["queue_full", "deadline_exceeded", "brain_unavailable"],
) -> None:
    """Link each actionable graph-first failure to one trace record and UDB fault."""
    fault_ref = await report_brain_read_outcome(
        tenant_id=tenant_id,
        query_kind="graph_first",
        fault_code=fault_code,
        fault_class=fault_class,
        state=state,
    )
    record_graph_first_read(
        request,
        outcome=outcome,
        degraded=False,
        queue_wait_ms=0,
        duration_ms=0,
        retryable=True,
        explanation=_degraded_explanation(),
        fault_ref=fault_ref,
    )


async def record_graph_first_execution(
    *,
    request: MemoryRead,
    execution: BrainReadExecution,
    explanation: GraphFirstRetrievalExplanationWire,
    state: GraphState,
    tenant_id: str,
) -> None:
    """Record exactly one normal, degraded, or no-evidence graph-first outcome."""
    if execution.degraded:
        fault_ref = await report_brain_read_outcome(
            tenant_id=tenant_id,
            query_kind="graph_first",
            fault_code="brain.read.degraded",
            fault_class="infra_fault",
            state=state,
        )
        record_graph_first_read(
            request,
            outcome=execution.outcome,
            degraded=True,
            queue_wait_ms=int(execution.queue_wait_ms),
            duration_ms=int(execution.duration_ms),
            retryable=True,
            explanation=_degraded_explanation(explanation),
            fault_ref=fault_ref,
        )
        return
    record_graph_first_read(
        request,
        outcome=("no_evidence" if explanation.outcome == "no_evidence" else execution.outcome),
        degraded=False,
        queue_wait_ms=int(execution.queue_wait_ms),
        duration_ms=int(execution.duration_ms),
        retryable=False,
        explanation=explanation,
    )


__all__ = (
    "record_graph_first_execution",
    "record_graph_first_failure",
    "record_graph_first_gate_off",
)
