"""Raw-content-free Execution Trace projection for consolidation lifecycle receipts."""

from __future__ import annotations

from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.consolidation_lifecycle import ConsolidationRunLifecycle
from contextunity.core.sdk.types import TraceStepWire, TraceUsageWire


def _zero_usage() -> TraceUsageWire:
    """Return the required zero-cost usage record for non-model lifecycle work."""
    return {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0}


def _attempt_id(*, run_id: UUID, receipt: str) -> UUID:
    """Derive a stable immutable attempt identity from one lifecycle receipt."""
    return uuid5(NAMESPACE_URL, f"contextunity:consolidation:{run_id}:{receipt}")


def _step(
    *,
    sequence: int,
    run_id: UUID,
    receipt: str,
    status: str,
    error_code: str | None = None,
) -> TraceStepWire:
    """Project one closed lifecycle receipt into a canonical terminal trace step."""
    step: TraceStepWire = {
        "sequence": sequence,
        "attempt_id": str(_attempt_id(run_id=run_id, receipt=receipt)),
        "kind": "node",
        "name": f"brain.consolidation.{receipt}",
        "status": "failed" if status == "failed" else "succeeded",
        "duration_ms": 0,
        "usage": _zero_usage(),
    }
    if error_code is not None:
        step["error_code"] = error_code
    return step


def consolidation_lifecycle_trace_steps(lifecycle: ConsolidationRunLifecycle) -> list[TraceStepWire]:
    """Return every planned activity and Curator receipt before terminal finalization."""
    steps = [
        _step(
            sequence=0,
            run_id=lifecycle.run_id,
            receipt=f"planning.{lifecycle.planning_state}",
            status="succeeded",
        )
    ]
    for activity in lifecycle.activities:
        for state in activity.states:
            failure = activity.failure
            error_code = None
            if state == "failed":
                if failure is None:
                    raise ValueError("failed consolidation activity lacks a closed failure code")
                error_code = f"consolidation.{failure}"
            steps.append(
                _step(
                    sequence=len(steps),
                    run_id=lifecycle.run_id,
                    receipt=f"activity.{activity.slot_id}.{state}",
                    status=state,
                    error_code=error_code,
                )
            )
    curation = lifecycle.curation
    if curation is not None:
        for state in curation.states:
            steps.append(
                _step(
                    sequence=len(steps),
                    run_id=lifecycle.run_id,
                    receipt=f"curation.{state}",
                    status=state,
                    error_code="consolidation.curation_failed" if state == "failed" else None,
                )
            )
    return steps


__all__ = ("consolidation_lifecycle_trace_steps",)
