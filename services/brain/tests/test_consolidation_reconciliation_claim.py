"""Concurrent running-replay fencing for Brain's sole Curator write."""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationWorkerResult,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef
from contextunity.core.search_cells import SearchScope
from services.brain.tests.engram_sqlite_test_support import (
    draft_ready_worker_result,
    source_managed_cell,
)

import contextunity.brain.storage.sqlite.consolidation_claims as sqlite_consolidation
from contextunity.brain.consolidation import (
    ConsolidationCoordinator,
    WorkerDispatchReceipt,
)
from contextunity.brain.core.config.main import ConsolidationConfig
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.curation_commit import (
    ConsolidationFaultContext,
    CuratedEngramOutcome,
)
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass
class _BarrierWorker:
    """A protocol-faithful Worker port that exposes two competing running replays."""

    tenant_id: str
    project_id: str
    dispatches: list[ConsolidationJob] = field(default_factory=list)
    status_calls: int = 0
    status_result: ConsolidationWorkerResult | None = None
    first_status_started: asyncio.Event = field(default_factory=asyncio.Event)
    second_status_started: asyncio.Event = field(default_factory=asyncio.Event)
    status_release: asyncio.Event = field(default_factory=asyncio.Event)

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        return (tenant_id, project_id) == (self.tenant_id, self.project_id)

    async def dispatch(
        self, *, tenant_id: str, project_id: str, job: ConsolidationJob
    ) -> WorkerDispatchReceipt:
        assert (tenant_id, project_id) == (self.tenant_id, self.project_id)
        self.dispatches.append(job)
        return WorkerDispatchReceipt(
            workflow_id=f"{tenant_id}:{project_id}:ConsolidationWorkflow-{job.run_id}",
            worker_run_id=f"worker-{job.run_id}",
        )

    async def get_task_status(
        self,
        *,
        tenant_id: str,
        project_id: str,
        workflow_id: str,
        job: ConsolidationJob,
    ) -> ConsolidationWorkerResult | None:
        assert (tenant_id, project_id) == (self.tenant_id, self.project_id)
        assert workflow_id.endswith(str(job.run_id))
        self.status_calls += 1
        if self.status_calls == 1:
            self.first_status_started.set()
        else:
            self.second_status_started.set()
        await self.status_release.wait()
        return self.status_result


@pytest.mark.asyncio
async def test_running_replays_claim_one_worker_result_before_the_sole_curator_call(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    """Only one replay may poll a ready draft and transition the durable run.

    Mutation detected: removing the running reconciliation claim lets both
    replays enter the barrier, so the loser does not return before release.
    """
    store = SqliteBrainStore(str(tmp_path / "reconciliation-claim.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    worker = _BarrierWorker(tenant_id=tenant_id, project_id=project_id)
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
    cell_id = UUID(source_managed_cell(store, user_id=user_id, scope_path="project.consolidation"))
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.consolidation"),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
    )
    curation_calls: list[UUID] = []
    original_curation = curator.curate_engram_candidate_with_outcome

    async def record_curation(
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
        consolidation_fault_context: ConsolidationFaultContext | None = None,
    ) -> CuratedEngramOutcome:
        curation_calls.append(command.operation_id)
        return await original_curation(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
            consolidation_fault_context=consolidation_fault_context,
        )

    monkeypatch.setattr(curator, "curate_engram_candidate_with_outcome", record_curation)
    running = await coordinator.start(subject=engram_subject, request=request)
    assert running.status == "running"
    assert len(worker.dispatches) == 1
    worker.status_result = draft_ready_worker_result(worker.dispatches[0])

    winner = asyncio.create_task(coordinator.start(subject=engram_subject, request=request))
    await asyncio.wait_for(worker.first_status_started.wait(), timeout=1)
    loser = asyncio.create_task(coordinator.start(subject=engram_subject, request=request))
    second_status = asyncio.create_task(worker.second_status_started.wait())
    results: tuple[ConsolidationRun | BaseException, ConsolidationRun | BaseException] | None = None
    try:
        done, _ = await asyncio.wait(
            (loser, second_status), timeout=1, return_when=asyncio.FIRST_COMPLETED
        )
        assert loser in done
    finally:
        worker.status_release.set()
        results = await asyncio.gather(winner, loser, return_exceptions=True)
        second_status.cancel()
        with suppress(asyncio.CancelledError):
            await second_status

    assert results is not None
    assert all(isinstance(result, ConsolidationRun) for result in results)
    terminal = await store.get_consolidation_run(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        run_id=running.run_id,
    )
    replayed = await coordinator.start(subject=engram_subject, request=request)
    with store.get_sqlite_connection() as db:
        engram_count = db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0]
        udb_occurrence_count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()[
            0
        ]

    assert worker.status_calls == 1
    assert curation_calls == [request.operation_id]
    assert terminal is not None
    assert isinstance(results[0], ConsolidationRun)
    assert isinstance(results[1], ConsolidationRun)
    assert (results[0].status, results[1].status) == ("committed", "running")
    assert (terminal.run.status, replayed.status) == ("committed", "committed")
    assert engram_count == 1
    assert udb_occurrence_count == 0


@pytest.mark.asyncio
async def test_claim_heartbeat_fences_replays_across_short_ttl_status_and_curation_waits(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    """One running replay retains its claim across both yielded remote side-effect intervals.

    Mutation detected: removing either renewal wrapper lets a second replay claim
    the expired row and invoke the corresponding Worker or Curator boundary.
    """
    short_ttl_seconds = 0.5
    store = SqliteBrainStore(str(tmp_path / "reconciliation-heartbeat.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _BarrierWorker(tenant_id=tenant_id, project_id=project_id)
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test"),
    )
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=curator,
    )
    cell_id = UUID(source_managed_cell(store, user_id=user_id, scope_path="project.consolidation"))
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.consolidation"),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
    )
    curation_started = asyncio.Event()
    curation_release = asyncio.Event()
    curation_calls: list[UUID] = []
    original_curation = curator.curate_engram_candidate_with_outcome

    async def delayed_curation(
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
        consolidation_fault_context: ConsolidationFaultContext | None = None,
    ) -> CuratedEngramOutcome:
        curation_calls.append(command.operation_id)
        curation_started.set()
        await curation_release.wait()
        return await original_curation(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
            consolidation_fault_context=consolidation_fault_context,
        )

    monkeypatch.setattr(curator, "curate_engram_candidate_with_outcome", delayed_curation)
    running = await coordinator.start(subject=engram_subject, request=request)
    assert running.status == "running"
    monkeypatch.setattr(sqlite_consolidation, "_DISPATCH_CLAIM_SECONDS", short_ttl_seconds)
    worker.status_result = draft_ready_worker_result(worker.dispatches[0])

    winner = asyncio.create_task(coordinator.start(subject=engram_subject, request=request))
    terminal: ConsolidationRun | None = None
    try:
        await asyncio.wait_for(worker.first_status_started.wait(), timeout=1)
        await asyncio.sleep(short_ttl_seconds * 2)
        status_loser = await coordinator.start(subject=engram_subject, request=request)
        assert worker.status_calls == 1
        assert status_loser.status == "running"

        worker.status_release.set()
        await asyncio.wait_for(curation_started.wait(), timeout=1)
        await asyncio.sleep(short_ttl_seconds * 2)
        curation_loser = await coordinator.start(subject=engram_subject, request=request)
        assert worker.status_calls == 1
        assert curation_calls == [request.operation_id]
        assert curation_loser.status == "running"

        curation_release.set()
        terminal = await winner
    finally:
        worker.status_release.set()
        curation_release.set()
        if not winner.done():
            await asyncio.wait_for(winner, timeout=1)

    assert terminal is not None
    with store.get_sqlite_connection() as db:
        engram_count = db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0]

    assert terminal.status == "committed"
    assert worker.status_calls == 1
    assert curation_calls == [request.operation_id]
    assert engram_count == 1


@pytest.mark.asyncio
async def test_lost_claim_heartbeat_cancels_worker_wait_and_re_reads_without_curation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    """A replay that loses its renewed claim cannot persist or cross the Curator boundary."""
    short_ttl_seconds = 0.06
    store = SqliteBrainStore(str(tmp_path / "lost-heartbeat.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _BarrierWorker(tenant_id=tenant_id, project_id=project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=EngramCurator(
            storage=store,
            settings=EngramPolicySettings(enabled=True, policy_version="test"),
        ),
    )
    cell_id = UUID(source_managed_cell(store, user_id=user_id, scope_path="project.consolidation"))
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.consolidation"),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
    )
    running = await coordinator.start(subject=engram_subject, request=request)
    assert running.status == "running"
    monkeypatch.setattr(sqlite_consolidation, "_DISPATCH_CLAIM_SECONDS", short_ttl_seconds)
    worker.status_result = draft_ready_worker_result(worker.dispatches[0])

    winner = asyncio.create_task(coordinator.start(subject=engram_subject, request=request))
    returned: ConsolidationRun | None = None
    try:
        await asyncio.wait_for(worker.first_status_started.wait(), timeout=1)
        with store.get_sqlite_connection() as db:
            db.execute(
                "UPDATE consolidation_runs SET dispatch_claim_id = ?, dispatch_claim_expires_at = ? "
                "WHERE run_id = ?",
                (str(uuid4()), time.time_ns() // 1_000_000 + 60_000, str(running.run_id)),
            )
        returned = await asyncio.wait_for(winner, timeout=1)
    finally:
        worker.status_release.set()
        if not winner.done():
            await asyncio.wait_for(winner, timeout=1)

    assert returned is not None
    with store.get_sqlite_connection() as db:
        engram_count = db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0]

    assert returned.status == "running"
    assert worker.status_calls == 1
    assert engram_count == 0
