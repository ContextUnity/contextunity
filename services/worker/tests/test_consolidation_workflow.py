"""Worker-only gate and dual-runtime seams for ConsolidationWorkflow."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.consolidation import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationEvidenceSnapshot,
    ConsolidationJob,
    ConsolidationRequest,
)
from contextunity.core.search_cells import SearchScope
from contextunity.worker.config import ConsolidationCycleConfig, WorkerConfig, reset_config, set_config
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.jobs.consolidation import (
    ConsolidationWorkflow,
    ConsolidationWorkflowInput,
    run_consolidation_activity,
)
from contextunity.worker.jobs.consolidation_runtime import run_consolidation_cycle
from contextunity.worker.jobs.workflow_dispatch import (
    prepare_registered_workflow,
    registered_workflow_types,
    workflow_capability,
)
from temporalio.common import RetryPolicy

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def reset_worker_config() -> Iterator[None]:
    """Keep the Worker C0 gate isolated between deterministic cases."""
    reset_config()
    yield
    reset_config()


def _job(*, evidence_refs: tuple[object, ...] = ()) -> ConsolidationJob:
    """Build one Brain-issued immutable Worker request."""
    request = ConsolidationRequest.model_validate(
        {
            "operation_id": uuid4(),
            "scope": SearchScope(mode="tenant"),
            "evidence_refs": evidence_refs,
        }
    )
    run_id = uuid4()
    snapshot = None
    if request.evidence_refs:
        analysis = "Brain-redacted evidence"
        snapshot = ConsolidationEvidenceSnapshot.model_validate(
            {
                "snapshot_id": uuid4(),
                "run_id": run_id,
                "tenant_id": "tenant-a",
                "project_id": "project-a",
                "request_digest": request.canonical_digest(),
                "entries": tuple(
                    {
                        "evidence_ref": reference.model_dump(mode="json"),
                        "source_hash": f"{index:x}" * 64,
                        "content_hash": hashlib.sha256(analysis.encode("utf-8")).hexdigest(),
                        "redacted_analysis": analysis,
                    }
                    for index, reference in enumerate(request.evidence_refs)
                ),
            },
        )
    return ConsolidationJob(
        run_id=run_id,
        tenant_id="tenant-a",
        project_id="project-a",
        request=request,
        plan_digest=request.canonical_digest(),
        snapshot=snapshot,
    )


def test_registered_workflow_set_adds_only_consolidation() -> None:
    """Both Worker engines admit exactly the two existing and one new type."""
    assert registered_workflow_types() == {
        "MemorySynthesisWorkflow",
        "EmbeddingEnrichmentSweepWorkflow",
        "ConsolidationWorkflow",
    }


def test_worker_gate_rejects_before_engine_dispatch() -> None:
    """A direct StartWorkflow cannot enqueue consolidation while C0 is disabled."""
    set_config(WorkerConfig(worker_tenants="tenant-a"))
    job = _job()

    with pytest.raises(WorkerValidationError, match="disabled by Worker policy"):
        _ = prepare_registered_workflow(
            "ConsolidationWorkflow",
            [job.model_dump(mode="json")],
            tenant_id="tenant-a",
        )


def test_project_bound_consolidation_rejects_foreign_project() -> None:
    """A Worker admission cannot substitute another project under the same tenant."""
    set_config(
        WorkerConfig(
            worker_tenants="tenant-a",
            consolidation_cycle=ConsolidationCycleConfig(enabled=True),
        )
    )
    job = _job()

    with pytest.raises(WorkerValidationError, match="authorized project"):
        _ = prepare_registered_workflow(
            "ConsolidationWorkflow",
            [job.model_dump(mode="json")],
            tenant_id="tenant-a",
            authorized_project_id="project-b",
        )


def test_worker_capability_is_read_only_and_tenant_scoped() -> None:
    """Brain preflight receives the exact C0 gate without constructing a job."""
    set_config(
        WorkerConfig(
            worker_tenants="tenant-a",
            consolidation_cycle=ConsolidationCycleConfig(enabled=True),
        )
    )

    assert workflow_capability("ConsolidationWorkflow", tenant_id="tenant-a") is True
    assert workflow_capability("ConsolidationWorkflow", tenant_id="tenant-b") is False
    with pytest.raises(WorkerValidationError, match="capability is unavailable"):
        _ = workflow_capability("MemorySynthesisWorkflow", tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_shared_runtime_returns_no_change_without_evidence() -> None:
    """PATH L/T share the no-change activity body without any memory mutation."""
    set_config(
        WorkerConfig(
            worker_tenants="tenant-a",
            consolidation_cycle=ConsolidationCycleConfig(enabled=True),
        )
    )

    result = await run_consolidation_cycle(_job())

    assert result.status == "no_change"
    assert result.reason == "insufficient_evidence"


@pytest.mark.asyncio
async def test_shared_runtime_rechecks_the_worker_gate() -> None:
    """An activity remains fail-closed if C0 flips after Brain preflight."""
    set_config(WorkerConfig(worker_tenants="tenant-a"))

    result = await run_consolidation_cycle(_job())

    assert result.status == "gate_off"
    assert result.reason == "worker_gate_off"


@pytest.mark.asyncio
async def test_shared_runtime_compiles_a_deterministic_closed_draft() -> None:
    """A pinned nonempty snapshot produces only the four redacted fan-in outputs."""
    set_config(
        WorkerConfig(
            worker_tenants="tenant-a",
            consolidation_cycle=ConsolidationCycleConfig(enabled=True),
        )
    )
    evidence_id = uuid4()
    job = _job(evidence_refs=({"kind": "brain_cell", "id": str(evidence_id)},))

    first = await run_consolidation_cycle(job)
    second = await run_consolidation_cycle(job)

    assert first == second
    assert first.status == "draft_ready"
    assert first.reason == "draft_compiled"
    assert first.draft is not None
    assert tuple(reference.slot_id for reference in first.draft.fan_in_refs) == CONSOLIDATION_ACTIVITY_SLOTS
    assert str(evidence_id) not in first.model_dump_json()
    assert "Brain-redacted evidence" in first.draft.markdown


@pytest.mark.asyncio
async def test_temporal_workflow_uses_the_resolved_worker_activity_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the Worker-resolved input controls the Temporal retry policy."""
    job = _job()
    expected = await run_consolidation_cycle(job)
    captured: list[RetryPolicy] = []

    async def _capture_activity(
        activity_call: object,
        *,
        args: list[object],
        start_to_close_timeout: timedelta,
        retry_policy: RetryPolicy,
    ) -> object:
        assert activity_call is run_consolidation_activity
        assert args == [job]
        assert start_to_close_timeout == timedelta(minutes=5)
        captured.append(retry_policy)
        return expected

    monkeypatch.setattr("contextunity.worker.jobs.consolidation.workflow.execute_activity", _capture_activity)
    result = await ConsolidationWorkflow().run(
        ConsolidationWorkflowInput(job=job, max_activity_attempts=3),
    )

    assert result == expected
    assert [policy.maximum_attempts for policy in captured] == [3]


def test_runtime_has_no_engine_or_brain_write_imports() -> None:
    """Shared execution remains independent of engines, Curator, and View writes."""
    source = Path("services/worker/src/contextunity/worker/jobs/consolidation_runtime.py").read_text(encoding="utf-8")

    assert "temporalio" not in source
    assert "huey" not in source
    assert "contextunity.brain" not in source
    assert "EngramCurator" not in source
