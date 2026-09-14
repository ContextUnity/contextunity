"""Coordinator-owned UDB reporting for generic Curator storage failures."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Never
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationWorkerResult,
)
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.search_cells import SearchScope
from services.brain.tests.engram_sqlite_test_support import (
    draft_ready_worker_result,
    source_managed_cell,
)

from contextunity.brain.consolidation import (
    ConsolidationCoordinator,
    WorkerDispatchReceipt,
)
from contextunity.brain.core.config.main import ConsolidationConfig
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass
class _ImmediateWorker:
    """Faithful immediate Worker port; Curator and Coordinator remain production code."""

    tenant_id: str
    project_id: str
    dispatches: list[ConsolidationJob] = field(default_factory=list)

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        return (tenant_id, project_id) == (self.tenant_id, self.project_id)

    async def dispatch(
        self, *, tenant_id: str, project_id: str, job: ConsolidationJob
    ) -> WorkerDispatchReceipt:
        assert (tenant_id, project_id) == (self.tenant_id, self.project_id)
        self.dispatches.append(job)
        return WorkerDispatchReceipt(
            workflow_id=f"{tenant_id}:{project_id}:ConsolidationWorkflow-{job.run_id}",
            worker_run_id=f"immediate-{job.run_id}",
            immediate_result=draft_ready_worker_result(job),
        )

    async def get_task_status(self, **_: object) -> ConsolidationWorkerResult | None:
        raise AssertionError("an immediate Worker result must not be polled")


@pytest.mark.asyncio
async def test_coordinator_owns_one_run_case_for_generic_curator_storage_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    """A consolidation context suppresses only the duplicate generic Curator report.

    Mutation detected: reporting the generic Curator fault while a run context is
    present creates a second operation-bound UDB occurrence and fails this exact
    durable case/lifecycle binding.
    """
    store = SqliteBrainStore(str(tmp_path / "curator-storage-fault.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    worker = _ImmediateWorker(tenant_id=tenant_id, project_id=project_id)
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test"),
        reporter=reporter,
    )
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=curator,
        reporter=reporter,
    )
    cell_id = UUID(
        source_managed_cell(
            store,
            user_id=user_id,
            scope_path="project.consolidation",
        )
    )
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.consolidation"),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
    )

    async def fail_curation_storage(**_: object) -> Never:
        raise OSError("curation storage unavailable")

    monkeypatch.setattr(store, "curate_engram", fail_curation_storage)
    terminal = await coordinator.start(subject=engram_subject, request=request)
    replayed = await coordinator.start(subject=engram_subject, request=request)
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        run_id=terminal.run_id,
    )
    with store.get_sqlite_connection() as db:
        occurrences = db.execute(
            "SELECT case_id, producer_id, fault_code FROM debug_case_occurrences"
        ).fetchall()
        engram_count = db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0]

    assert (terminal.status, terminal.reason, terminal.awaiting_resume) == (
        "failed",
        "curation_unavailable",
        False,
    )
    assert terminal.udb_case_id is not None
    assert replayed == terminal
    assert stored is not None and stored.run == terminal
    assert terminal.lifecycle is not None
    assert terminal.lifecycle.curation is not None
    assert terminal.lifecycle.curation.states == ("started", "failed")
    assert terminal.lifecycle.curation.udb_case_id == terminal.udb_case_id
    assert all(
        activity.states == ("planned", "started", "completed")
        for activity in terminal.lifecycle.activities
    )
    assert all(activity.udb_case_id is None for activity in terminal.lifecycle.activities)
    assert len(occurrences) == 1
    assert UUID(occurrences[0]["case_id"]) == terminal.udb_case_id
    assert (occurrences[0]["producer_id"], occurrences[0]["fault_code"]) == (
        "brain:consolidation",
        "brain.consolidation.projection_failure",
    )
    assert len(worker.dispatches) == 1
    assert engram_count == 0
