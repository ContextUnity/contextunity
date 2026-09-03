"""Closed Router Task-DAG fan-in contracts and fail-closed reducers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from contextunity.router.cortex.task_dag import (
    ContributionPayloadRef,
    CoordinationFrame,
    GraphContribution,
    TaskDagLifecycleError,
)
from contextunity.router.modules.observability.run_evidence import ContributionRef, EvidenceHash

RUN_ID = UUID("00000000-0000-4000-8000-000000000001")
ATTEMPT_ID = UUID("00000000-0000-4000-8000-000000000002")


def _payload_ref(*, tenant_id: str = "tenant-1") -> ContributionPayloadRef:
    return ContributionPayloadRef(
        memory_ref=UUID("00000000-0000-4000-8000-000000000003"),
        content_hash=EvidenceHash("a" * 64),
        origin_tenant_id=tenant_id,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def _contribution(
    *,
    slot_id: str,
    contribution_id: UUID | None = None,
    tenant_id: str = "tenant-1",
    payload_ref: ContributionPayloadRef | None = None,
) -> GraphContribution:
    return GraphContribution(
        contribution_ref=ContributionRef(contribution_id or uuid4()),
        dag_id="dag-1",
        group_id="fanout-1",
        slot_id=slot_id,
        producer_node_id=f"worker-{slot_id}",
        attempt_id=ATTEMPT_ID,
        run_id=RUN_ID,
        tenant_id=tenant_id,
        payload_ref=payload_ref or _payload_ref(tenant_id=tenant_id),
    )


def test_three_slot_fan_in_is_deterministic_and_idempotent() -> None:
    frame = CoordinationFrame.empty(
        dag_id="dag-1",
        group_id="fanout-1",
        run_id=RUN_ID,
        tenant_id="tenant-1",
        expected_slots=("a", "b", "c"),
    )
    contribution_a = _contribution(slot_id="a")

    frame = (
        frame.add(contribution_a).add(_contribution(slot_id="c")).add(_contribution(slot_id="b"))
    )
    assert tuple(contribution.slot_id for contribution in frame.require_complete()) == (
        "a",
        "b",
        "c",
    )
    assert frame.add(contribution_a) is frame


def test_fan_in_rejects_duplicate_conflict_missing_slot_and_tenant_spoof() -> None:
    frame = CoordinationFrame.empty(
        dag_id="dag-1",
        group_id="fanout-1",
        run_id=RUN_ID,
        tenant_id="tenant-1",
        expected_slots=("a", "b"),
    )
    frame = frame.add(_contribution(slot_id="a"))

    with pytest.raises(TaskDagLifecycleError, match="missing expected slots"):
        frame.require_complete()
    with pytest.raises(TaskDagLifecycleError, match="conflicting duplicate slot"):
        frame.add(_contribution(slot_id="a"))
    with pytest.raises(TaskDagLifecycleError, match="unexpected contribution slot"):
        frame.add(_contribution(slot_id="other"))
    with pytest.raises(TaskDagLifecycleError, match="tenant"):
        frame.add(_contribution(slot_id="b", tenant_id="tenant-2"))


def test_contribution_payload_ref_rejects_expiry_and_cross_tenant_payload() -> None:
    with pytest.raises(TaskDagLifecycleError, match="expired"):
        ContributionPayloadRef(
            memory_ref=UUID("00000000-0000-4000-8000-000000000004"),
            content_hash=EvidenceHash("b" * 64),
            origin_tenant_id="tenant-1",
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )

    with pytest.raises(TaskDagLifecycleError, match="payload ref tenant"):
        _contribution(
            slot_id="a",
            tenant_id="tenant-1",
            payload_ref=_payload_ref(tenant_id="tenant-2"),
        )


pytestmark = pytest.mark.ordinary
