"""Brain coordination tests for durable Worker consolidation dispatch."""

from __future__ import annotations

import asyncio
import json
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
from contextunity.core.engrams import EngramEvidenceUuidRef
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
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


def _request(trace_id: UUID | None = None) -> ConsolidationRequest:
    """Build a request, optionally bound to a persisted terminal trace."""
    evidence = (
        EngramEvidenceUuidRef(kind="brain_cell", id=uuid4())
        if trace_id is None
        else EngramEvidenceUuidRef(kind="execution_trace", id=trace_id)
    )
    return ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="tenant"),
        evidence_refs=(evidence,),
    )


def _seed_terminal_trace(store: SqliteBrainStore, subject: EngramVerifiedSubject) -> UUID:
    """Persist the minimal owner-bound terminal trace accepted by Brain."""
    tenant_id, user_id, project_id = subject.row_keys()
    trace_id = uuid4()
    with store.get_sqlite_connection() as db:
        db.execute(
            """
            INSERT INTO execution_traces (
                id, tenant_id, agent_id, user_id, metadata, graph_run_id,
                payload_digest, terminal_status, final_verdict
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(trace_id),
                tenant_id,
                "consolidation-test",
                user_id,
                json.dumps({"project_id": project_id}),
                str(uuid4()),
                "a" * 64,
                "succeeded",
                "{}",
            ),
        )
    return trace_id


def _curator(store: SqliteBrainStore) -> EngramCurator:
    """Build the real Curator even when this dispatch test does not reach it."""
    return EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test")
    )


@dataclass
class _RecordingWorker:
    """Deterministic Worker port that observes the persistent pre-dispatch state."""

    store: SqliteBrainStore
    tenant_id: str
    user_id: str
    project_id: str
    enabled: bool = True
    fail_dispatch: bool = False
    capability_calls: list[tuple[str, str]] = field(default_factory=list)
    dispatches: list[ConsolidationJob] = field(default_factory=list)
    states_at_dispatch: list[str] = field(default_factory=list)
    status_result: ConsolidationWorkerResult | None = None
    immediate_result: ConsolidationWorkerResult | None = None
    status_calls: list[tuple[str, UUID]] = field(default_factory=list)
    dispatch_started: asyncio.Event | None = None
    dispatch_release: asyncio.Event | None = None

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        self.capability_calls.append((tenant_id, project_id))
        return self.enabled

    async def dispatch(
        self,
        *,
        tenant_id: str,
        project_id: str,
        job: ConsolidationJob,
    ) -> WorkerDispatchReceipt:
        assert (tenant_id, project_id) == (self.tenant_id, self.project_id)
        pending = await self.store.get_consolidation_run(
            tenant_id=tenant_id,
            user_id=self.user_id,
            project_id=project_id,
            run_id=job.run_id,
        )
        assert pending is not None
        self.states_at_dispatch.append(pending.run.status)
        self.dispatches.append(job)
        if self.dispatch_started is not None:
            self.dispatch_started.set()
        if self.dispatch_release is not None:
            await self.dispatch_release.wait()
        if self.fail_dispatch:
            raise OSError("Worker endpoint is unavailable")
        return WorkerDispatchReceipt(
            workflow_id=f"{tenant_id}:{project_id}:ConsolidationWorkflow-{job.run_id}",
            worker_run_id=f"worker-{job.run_id}",
            immediate_result=self.immediate_result,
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
        self.status_calls.append((workflow_id, job.run_id))
        return self.status_result


@pytest.mark.asyncio
async def test_dual_gate_dispatches_once_after_durable_pending_ledger_state(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A true Brain and Worker gate produces one stable Worker dispatch."""
    store = SqliteBrainStore(str(tmp_path / "dispatch.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))

    run = await coordinator.start(subject=engram_subject, request=request)
    replayed = await coordinator.start(subject=engram_subject, request=request)

    assert run.status == "running"
    assert run.awaiting_resume is False
    assert run.worker_workflow_id is not None
    assert run.worker_run_id is not None
    assert replayed == run
    assert worker.capability_calls == [(tenant_id, project_id), (tenant_id, project_id)]
    assert worker.states_at_dispatch == ["dispatch_pending"]
    assert worker.status_calls == [(run.worker_workflow_id, run.run_id)]
    assert len(worker.dispatches) == 1
    assert {job.run_id for job in worker.dispatches} == {run.run_id}
    assert {job.plan_digest for job in worker.dispatches} == {request.canonical_digest()}
    assert all(job.snapshot is not None for job in worker.dispatches)
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        run_id=run.run_id,
    )
    assert stored is not None
    assert stored.run == run


@pytest.mark.asyncio
async def test_concurrent_same_operation_claims_one_worker_dispatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    """A heartbeat keeps the sole dispatch lease live beyond its short original TTL."""
    short_ttl_seconds = 0.5
    monkeypatch.setattr(sqlite_consolidation, "_DISPATCH_CLAIM_SECONDS", short_ttl_seconds)
    store = SqliteBrainStore(str(tmp_path / "concurrent-dispatch.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    dispatch_started = asyncio.Event()
    dispatch_release = asyncio.Event()
    worker = _RecordingWorker(
        store,
        tenant_id,
        user_id,
        project_id,
        dispatch_started=dispatch_started,
        dispatch_release=dispatch_release,
    )
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))

    first = asyncio.create_task(coordinator.start(subject=engram_subject, request=request))
    second: asyncio.Task[ConsolidationRun] | None = None
    first_run: ConsolidationRun | None = None
    second_run: ConsolidationRun | None = None
    try:
        await asyncio.wait_for(dispatch_started.wait(), timeout=1)
        await asyncio.sleep(short_ttl_seconds * 2)
        second = asyncio.create_task(coordinator.start(subject=engram_subject, request=request))
        await asyncio.sleep(0)

        assert len(worker.dispatches) == 1
        dispatch_release.set()
        first_run = await first
        second_run = await second
    finally:
        dispatch_release.set()
        for task in (first, second):
            if task is not None and not task.done():
                await asyncio.wait_for(task, timeout=1)

    assert first_run is not None
    assert second_run is not None
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        run_id=first_run.run_id,
    )

    assert first_run.status == "running"
    assert second_run.status in {"dispatch_pending", "running"}
    assert stored is not None and stored.run.status == "running"
    assert [job.run_id for job in worker.dispatches] == [first_run.run_id]


@pytest.mark.asyncio
async def test_pre_renewal_loss_never_constructs_a_worker_dispatch_awaitable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
    recwarn: pytest.WarningsRecorder,
) -> None:
    """A rejected initial lease renewal invokes neither Worker nor an unawaited coroutine."""
    store = SqliteBrainStore(str(tmp_path / "pre-renewal-loss.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )

    async def reject_claim_renewal(*_: object, **__: object) -> bool:
        return False

    monkeypatch.setattr(store, "renew_consolidation_claim", reject_claim_renewal)
    result = await coordinator.start(
        subject=engram_subject,
        request=_request(_seed_terminal_trace(store, engram_subject)),
    )

    assert result.status == "dispatch_pending"
    assert worker.dispatches == []
    assert not [warning for warning in recwarn if warning.category is RuntimeWarning]


@pytest.mark.asyncio
async def test_coordinator_selects_visible_cells_under_tenant_and_descendant_scopes(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Selection precedes the ledger digest and preserves the requested descendant bound."""
    store = SqliteBrainStore(str(tmp_path / "coordinator-selection.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    selected_id = source_managed_cell(store, user_id=user_id, scope_path="project.alpha")
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    tenant_request = ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))

    tenant_run = await coordinator.start(subject=engram_subject, request=tenant_request)
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id, user_id=user_id, project_id=project_id, run_id=tenant_run.run_id
    )
    descendant_run = await coordinator.start(
        subject=engram_subject,
        request=ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="descendants", path="project", max_depth=2),
        ),
    )

    assert tenant_run.status == "running"
    assert stored is not None
    expected = EngramEvidenceUuidRef(kind="brain_cell", id=UUID(selected_id))
    assert stored.request.evidence_refs == (expected,)
    assert worker.dispatches[0].request.evidence_refs == (expected,)
    assert descendant_run.status == "running"
    assert len(worker.dispatches) == 2
    assert worker.dispatches[1].request.evidence_refs == (expected,)


@pytest.mark.asyncio
async def test_disabled_brain_or_worker_gate_is_terminal_without_worker_dispatch(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Neither C0 gate enables the other or permits an outbound Worker start."""
    tenant_id, user_id, project_id = engram_subject.row_keys()
    brain_off_store = SqliteBrainStore(str(tmp_path / "brain-off.sqlite3"))
    brain_off_worker = _RecordingWorker(brain_off_store, tenant_id, user_id, project_id)
    brain_off = ConsolidationCoordinator(
        storage=brain_off_store,
        settings=ConsolidationConfig(enabled=False),
        worker=brain_off_worker,
        curator=_curator(brain_off_store),
    )
    worker_off_store = SqliteBrainStore(str(tmp_path / "worker-off.sqlite3"))
    worker_off = _RecordingWorker(worker_off_store, tenant_id, user_id, project_id, enabled=False)
    brain_on = ConsolidationCoordinator(
        storage=worker_off_store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker_off,
        curator=_curator(worker_off_store),
    )

    brain_off_run = await brain_off.start(subject=engram_subject, request=_request())
    worker_off_run = await brain_on.start(
        subject=engram_subject,
        request=ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant")),
    )

    assert (brain_off_run.status, brain_off_run.reason) == ("gate_off", "brain_gate_off")
    assert brain_off_worker.capability_calls == []
    assert brain_off_worker.dispatches == []
    assert (worker_off_run.status, worker_off_run.reason) == ("gate_off", "worker_gate_off")
    assert worker_off.capability_calls == [(tenant_id, project_id)]
    assert worker_off.dispatches == []


@pytest.mark.asyncio
async def test_ambiguous_worker_dispatch_failure_stays_pending_for_stable_identity_reattach(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A lost reply cannot falsely terminalize a Worker run that may exist."""
    store = SqliteBrainStore(str(tmp_path / "dispatch-failure.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id, fail_dispatch=True)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )

    request = _request(_seed_terminal_trace(store, engram_subject))
    run = await coordinator.start(subject=engram_subject, request=request)
    replayed = await coordinator.start(subject=engram_subject, request=request)

    assert (run.status, run.reason, run.awaiting_resume) == (
        "dispatch_pending",
        "worker_dispatch_unconfirmed",
        True,
    )
    assert replayed == run
    assert run.worker_workflow_id is None
    assert worker.states_at_dispatch == ["dispatch_pending", "dispatch_pending"]
    assert [job.run_id for job in worker.dispatches] == [run.run_id, run.run_id]


@pytest.mark.asyncio
async def test_running_start_reconciliation_consumes_one_typed_result_only_once(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """The same Start replay polls once, terminalizes once, then remains read-only."""
    store = SqliteBrainStore(str(tmp_path / "running-reconciliation.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))

    running = await coordinator.start(subject=engram_subject, request=request)
    worker.status_result = ConsolidationWorkerResult(
        run_id=running.run_id,
        plan_digest=request.canonical_digest(),
        status="no_change",
        reason="insufficient_evidence",
    )
    terminal = await coordinator.start(subject=engram_subject, request=request)
    replayed = await coordinator.start(subject=engram_subject, request=request)

    assert (terminal.status, terminal.reason) == ("no_change", "insufficient_evidence")
    assert replayed == terminal
    assert worker.status_calls == [(running.worker_workflow_id, running.run_id)]
    assert len(worker.dispatches) == 1
    assert terminal.lifecycle is not None
    assert running.lifecycle is not None
    assert terminal.lifecycle.is_successor_of(running.lifecycle)
    assert all(
        activity.states == ("planned", "started", "no_change")
        for activity in terminal.lifecycle.activities
    )
    assert {activity.no_change_reason for activity in terminal.lifecycle.activities} == {
        "worker_no_change"
    }
    assert all(activity.udb_case_id is None for activity in terminal.lifecycle.activities)


@pytest.mark.asyncio
async def test_verified_fan_in_persists_a_monotonic_lifecycle_before_curation(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Verified Worker receipts complete all slots before Brain reaches a no-cell terminal."""
    store = SqliteBrainStore(str(tmp_path / "fan-in-lifecycle.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))

    running = await coordinator.start(subject=engram_subject, request=request)
    worker.status_result = draft_ready_worker_result(worker.dispatches[0])
    terminal = await coordinator.start(subject=engram_subject, request=request)
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id, user_id=user_id, project_id=project_id, run_id=running.run_id
    )

    assert (terminal.status, terminal.reason) == ("no_change", "no_cell_anchor")
    assert running.lifecycle is not None
    assert terminal.lifecycle is not None
    assert terminal.lifecycle.is_successor_of(running.lifecycle)
    assert all(activity.state == "completed" for activity in terminal.lifecycle.activities)
    assert all(activity.fan_in_ref is not None for activity in terminal.lifecycle.activities)
    assert stored is not None and stored.run.lifecycle == terminal.lifecycle


@pytest.mark.asyncio
async def test_terminal_worker_failure_reports_once_without_an_engram(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A typed Worker failure terminalizes Brain's run before Curator is reachable."""
    store = SqliteBrainStore(str(tmp_path / "worker-failure.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
        reporter=reporter,
    )
    request = _request(_seed_terminal_trace(store, engram_subject))
    running = await coordinator.start(subject=engram_subject, request=request)
    worker.status_result = ConsolidationWorkerResult(
        run_id=running.run_id,
        plan_digest=request.canonical_digest(),
        status="failed",
        reason="worker_execution_failed",
    )

    failed = await coordinator.start(subject=engram_subject, request=request)
    replayed = await coordinator.start(subject=engram_subject, request=request)
    with store.get_sqlite_connection() as db:
        engram_count = db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0]
        case_count = db.execute(
            "SELECT COUNT(*) FROM debug_cases WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()[0]

    assert (failed.status, failed.reason, failed.awaiting_resume) == (
        "failed",
        "worker_execution_failed",
        False,
    )
    assert failed.udb_case_id is not None
    assert running.lifecycle is not None
    assert failed.lifecycle is not None
    assert failed.lifecycle.is_successor_of(running.lifecycle)
    assert {activity.state for activity in failed.lifecycle.activities} == {"failed"}
    assert {activity.failure for activity in failed.lifecycle.activities} == {"execution_failed"}
    assert {activity.udb_case_id for activity in failed.lifecycle.activities} == {
        failed.udb_case_id
    }
    assert replayed == failed
    assert worker.status_calls == [(running.worker_workflow_id, running.run_id)]
    assert engram_count == 0
    assert case_count == 1


@pytest.mark.asyncio
async def test_running_reconciliation_rejects_foreign_worker_result(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A typed WorkerPort result cannot terminalize a different Brain-owned run."""
    store = SqliteBrainStore(str(tmp_path / "foreign-worker-result.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))
    running = await coordinator.start(subject=engram_subject, request=request)
    worker.status_result = ConsolidationWorkerResult(
        run_id=uuid4(),
        plan_digest=request.canonical_digest(),
        status="no_change",
        reason="insufficient_evidence",
    )

    terminal = await coordinator.start(subject=engram_subject, request=request)
    replayed = await coordinator.start(subject=engram_subject, request=request)

    assert (terminal.status, terminal.reason) == ("failed", "worker_result_invalid")
    assert replayed == terminal
    assert worker.status_calls == [(running.worker_workflow_id, running.run_id)]
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        run_id=running.run_id,
    )
    assert stored is not None
    assert stored.run == terminal


@pytest.mark.asyncio
async def test_running_reconciliation_rejects_worker_result_with_forged_terminal_reason(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A Worker result bypassing construction cannot suppress the actionable failure path.

    Mutation detected: accepting ``gate_off`` with ``worker_execution_failed``
    would persist expected no-change and omit the run-linked UDB case.
    """
    store = SqliteBrainStore(str(tmp_path / "forged-worker-reason.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
        reporter=reporter,
    )
    request = _request(_seed_terminal_trace(store, engram_subject))
    running = await coordinator.start(subject=engram_subject, request=request)
    worker.status_result = ConsolidationWorkerResult.model_construct(
        run_id=running.run_id,
        plan_digest=request.canonical_digest(),
        status="gate_off",
        reason="worker_execution_failed",
        draft=None,
    )

    failed = await coordinator.start(subject=engram_subject, request=request)

    assert (failed.status, failed.reason) == ("failed", "worker_result_invalid")
    assert failed.udb_case_id is not None
    assert failed.lifecycle is not None
    assert {activity.failure for activity in failed.lifecycle.activities} == {"result_invalid"}


@pytest.mark.asyncio
async def test_immediate_receipt_rejects_foreign_worker_result(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """The immediate completion path has the same Brain-owned result fence."""
    store = SqliteBrainStore(str(tmp_path / "foreign-immediate-result.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))
    worker.immediate_result = ConsolidationWorkerResult(
        run_id=uuid4(),
        plan_digest=request.canonical_digest(),
        status="no_change",
        reason="insufficient_evidence",
    )

    terminal = await coordinator.start(subject=engram_subject, request=request)

    assert (terminal.status, terminal.reason) == ("failed", "worker_result_invalid")
    assert worker.status_calls == []
    stored = await store.get_consolidation_run(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        run_id=terminal.run_id,
    )
    assert stored is not None
    assert stored.run == terminal


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ("run_id", "plan_digest"))
async def test_running_reconciliation_rejects_unfenced_draft(
    field: str, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A typed result bypassing model validation cannot send a stale draft to Curator."""
    store = SqliteBrainStore(str(tmp_path / f"unfenced-draft-{field}.sqlite3"))
    tenant_id, user_id, project_id = engram_subject.row_keys()
    worker = _RecordingWorker(store, tenant_id, user_id, project_id)
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=worker,
        curator=_curator(store),
    )
    request = _request(_seed_terminal_trace(store, engram_subject))
    running = await coordinator.start(subject=engram_subject, request=request)
    valid_result = draft_ready_worker_result(worker.dispatches[0])
    assert valid_result.draft is not None
    stale_value = uuid4() if field == "run_id" else "b" * 64
    worker.status_result = valid_result.model_copy(
        update={"draft": valid_result.draft.model_copy(update={field: stale_value})}
    )

    terminal = await coordinator.start(subject=engram_subject, request=request)

    assert (terminal.status, terminal.reason) == ("failed", "worker_draft_invalid")
    assert worker.status_calls == [(running.worker_workflow_id, running.run_id)]
