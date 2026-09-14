"""Closed Execution Trace projection for Brain-owned consolidation lifecycle receipts."""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from contextunity.core.consolidation import ConsolidationRunLifecycle, GraphFanInRef
from contextunity.core.sdk.consolidation_trace import consolidation_lifecycle_trace_steps

pytestmark = pytest.mark.unit

_LIFECYCLE_TRACE_STEP_KEYS = frozenset(
    {
        "sequence",
        "attempt_id",
        "kind",
        "name",
        "status",
        "duration_ms",
        "usage",
    }
)


def test_lifecycle_projection_keeps_all_closed_activity_states_without_worker_content() -> None:
    """Terminal Trace steps contain lifecycle facts and fan-in identities, never draft output."""
    run_id = uuid4()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=run_id,
        tenant_id="tenant-a",
        project_id="project-a",
        plan_digest="a" * 64,
        snapshot_id=uuid4(),
    )
    for slot_id in ("grouping", "support_contradiction", "draft", "quality"):
        lifecycle = lifecycle.start_activity(slot_id)
        lifecycle = lifecycle.complete_activity(
            GraphFanInRef(
                run_id=run_id,
                tenant_id="tenant-a",
                slot_id=slot_id,
                payload_ref=uuid4(),
                content_hash="b" * 64,
            )
        )
    lifecycle = lifecycle.start_curation().finish_curation("written")

    steps = consolidation_lifecycle_trace_steps(lifecycle)
    repeat_steps = consolidation_lifecycle_trace_steps(lifecycle)
    receipts = (
        "planning.planned",
        *(
            f"activity.{slot_id}.{state}"
            for slot_id in ("grouping", "support_contradiction", "draft", "quality")
            for state in ("planned", "started", "completed")
        ),
        "curation.started",
        "curation.written",
    )

    assert [step["sequence"] for step in steps] == list(range(len(steps)))
    assert [step["name"] for step in steps] == [f"brain.consolidation.{receipt}" for receipt in receipts]
    assert [step["attempt_id"] for step in steps] == [
        str(uuid5(NAMESPACE_URL, f"contextunity:consolidation:{run_id}:{receipt}")) for receipt in receipts
    ]
    assert [step["attempt_id"] for step in repeat_steps] == [step["attempt_id"] for step in steps]
    assert len({step["attempt_id"] for step in steps}) == len(steps)
    assert all(step["kind"] == "node" for step in steps)
    assert all(step["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0} for step in steps)
    assert all(frozenset(step) == _LIFECYCLE_TRACE_STEP_KEYS for step in steps)
