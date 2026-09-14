"""Terminal trace persistence for Brain-owned consolidation lifecycle receipts."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunLifecycle,
    ConsolidationWorkerResult,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import JsonDict

import contextunity.brain.core as brain_core
from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.consolidation.trace import ConsolidationTraceRecorder
from contextunity.brain.consolidation.transitions import ConsolidationRunTransitions
from contextunity.brain.consolidation.worker_dispatch import WorkerDispatchReceipt
from contextunity.brain.core.config.main import BrainConfig, ConsolidationConfig
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore


class _FailingTraceStore(SqliteBrainStore):
    """Exercise the recorder's post-ledger failure boundary."""

    async def finalize_execution_trace(self, *, terminal_trace: JsonDict) -> JsonDict:
        """Simulate a terminal-trace storage fault after the ledger is durable."""
        raise RuntimeError("trace storage unavailable")


class _PostLedgerTraceStore(SqliteBrainStore):
    """Assert finalization observes the terminal run only after its ledger update."""

    expected_record: StoredConsolidationRun | None = None
    finalized_after_ledger = False

    async def finalize_execution_trace(self, *, terminal_trace: JsonDict) -> JsonDict:
        """Check the durable terminal status before delegating immutable finalization."""
        record = self.expected_record
        assert record is not None
        persisted = await self.get_consolidation_run(
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            run_id=record.run.run_id,
        )
        self.finalized_after_ledger = persisted is not None and persisted.run.status == "no_change"
        return await super().finalize_execution_trace(terminal_trace=terminal_trace)


class _EnabledWorker:
    """Keep the composition test at Brain admission without a Worker transport call."""

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        """Admit an evidence-empty plan so Brain creates its terminal lifecycle."""
        return True

    async def dispatch(
        self,
        *,
        tenant_id: str,
        project_id: str,
        job: ConsolidationJob,
    ) -> WorkerDispatchReceipt:
        """Reject unexpected dispatch from the no-evidence composition path."""
        raise AssertionError("empty evidence must not dispatch Worker")

    async def get_task_status(
        self,
        *,
        tenant_id: str,
        project_id: str,
        workflow_id: str,
        job: ConsolidationJob,
    ) -> ConsolidationWorkerResult | None:
        """No workflow exists when admission resolves no-change."""
        return None


def _record() -> StoredConsolidationRun:
    """Build an initial no-change run that is terminal before Worker dispatch."""
    request = ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))
    run_id = uuid4()
    return StoredConsolidationRun(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        request=request,
        run=ConsolidationRun(
            run_id=run_id,
            operation_id=request.operation_id,
            request_digest=request.canonical_digest(),
            status="no_change",
            scope=request.scope,
            reason="no_evidence",
            lifecycle=ConsolidationRunLifecycle.no_change(
                run_id=run_id,
                tenant_id="tenant-a",
                project_id="project-a",
                plan_digest=request.canonical_digest(),
            ),
        ),
    )


@pytest.mark.asyncio
async def test_no_change_lifecycle_finalizes_one_immutable_terminal_trace(tmp_path: Path) -> None:
    """Recorder runs after durable state and replays only through finalization idempotence."""
    store = SqliteBrainStore(str(tmp_path / "consolidation-trace.sqlite3"))
    record = _record()
    await store.create_or_get_consolidation_run(record)
    recorder = ConsolidationTraceRecorder(storage=store)

    created = await recorder.record_terminal(record=record, run=record.run)
    duplicate = await recorder.record_terminal(record=record, run=record.run)

    assert created is not None
    assert duplicate is not None
    assert created["outcome"] == "created"
    assert duplicate["outcome"] == "duplicate"
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            "SELECT id, graph_run_id, payload_digest, steps FROM execution_traces WHERE graph_run_id = ?",
            (str(record.run.run_id),),
        ).fetchone()
    assert row is not None
    assert UUID(str(row[0]))
    assert row[1] == str(record.run.run_id)
    assert json.loads(str(row[3]))[0]["name"] == "brain.consolidation.planning.no_change"


@pytest.mark.asyncio
async def test_worker_gate_off_trace_closes_started_slots_without_fan_in(tmp_path: Path) -> None:
    """A dispatched gate-off contributes terminal no-output activity steps."""
    store = SqliteBrainStore(str(tmp_path / "consolidation-gate-off-trace.sqlite3"))
    record = _record()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=record.run.run_id,
        tenant_id=record.tenant_id,
        project_id=record.project_id,
        plan_digest=record.run.request_digest,
        snapshot_id=uuid4(),
    )
    record = StoredConsolidationRun(
        tenant_id=record.tenant_id,
        user_id=record.user_id,
        project_id=record.project_id,
        request=record.request,
        run=ConsolidationRun(
            run_id=record.run.run_id,
            operation_id=record.request.operation_id,
            request_digest=record.run.request_digest,
            status="dispatch_pending",
            scope=record.request.scope,
            lifecycle=lifecycle,
        ),
    )
    for activity in lifecycle.activities:
        lifecycle = lifecycle.start_activity(activity.slot_id)
    run = record.run.model_copy(
        update={
            "status": "gate_off",
            "reason": "worker_gate_off",
            "lifecycle": lifecycle.close_no_change("gate_off"),
        }
    )
    record = record.with_run(run)
    await store.create_or_get_consolidation_run(record)

    trace = await ConsolidationTraceRecorder(storage=store).record_terminal(record=record, run=run)

    assert trace is not None
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            "SELECT steps FROM execution_traces WHERE graph_run_id = ?",
            (str(run.run_id),),
        ).fetchone()
    assert row is not None
    steps = json.loads(str(row[0]))
    assert [step["name"] for step in steps if step["name"].endswith(".no_change")] == [
        f"brain.consolidation.activity.{slot}.no_change"
        for slot in ("grouping", "support_contradiction", "draft", "quality")
    ]
    assert all("error_code" not in step for step in steps)


@pytest.mark.asyncio
async def test_trace_failure_keeps_the_durable_terminal_run(tmp_path: Path) -> None:
    """Observability failure cannot roll back or ambiguously fail a committed terminal run."""
    store = _FailingTraceStore(str(tmp_path / "consolidation-trace-failure.sqlite3"))
    record = _record()
    await store.create_or_get_consolidation_run(record)

    assert (
        await ConsolidationTraceRecorder(storage=store).record_terminal(
            record=record, run=record.run
        )
        is None
    )
    assert (
        await store.get_consolidation_run(
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            run_id=record.run.run_id,
        )
        == record
    )


@pytest.mark.asyncio
async def test_terminal_transition_finalizes_trace_only_after_ledger_write(tmp_path: Path) -> None:
    """The normal transition path writes its terminal trace after durable no-change state."""
    store = _PostLedgerTraceStore(str(tmp_path / "consolidation-transition-trace.sqlite3"))
    record = _record()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=record.run.run_id,
        tenant_id=record.tenant_id,
        project_id=record.project_id,
        plan_digest=record.run.request_digest,
        snapshot_id=uuid4(),
    )
    record = StoredConsolidationRun(
        tenant_id=record.tenant_id,
        user_id=record.user_id,
        project_id=record.project_id,
        request=record.request,
        run=ConsolidationRun(
            run_id=record.run.run_id,
            operation_id=record.request.operation_id,
            request_digest=record.run.request_digest,
            status="running",
            scope=record.request.scope,
            worker_workflow_id="workflow-a",
            worker_run_id="worker-run-a",
            lifecycle=lifecycle,
        ),
    )
    store.expected_record = record
    await store.create_or_get_consolidation_run(record)
    transitions = ConsolidationRunTransitions(
        storage=store,
        reporter=None,
        trace_recorder=ConsolidationTraceRecorder(storage=store),
    )

    terminal = await transitions.persist_expected_no_change(
        record,
        status="no_change",
        reason="evidence_unavailable",
        activity_reason="snapshot_unavailable",
        dispatch_claim_id=None,
    )

    persisted = await store.get_consolidation_run(
        tenant_id=record.tenant_id,
        user_id=record.user_id,
        project_id=record.project_id,
        run_id=record.run.run_id,
    )
    assert persisted is not None
    assert persisted.run == terminal
    assert store.finalized_after_ledger
    assert (terminal.worker_workflow_id, terminal.worker_run_id) == (None, None)
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            "SELECT graph_run_id FROM execution_traces WHERE graph_run_id = ?",
            (str(terminal.run_id),),
        ).fetchone()
    assert row is not None
    assert row[0] == str(terminal.run_id)


@pytest.mark.asyncio
async def test_brain_service_composition_records_initial_no_change_trace(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    """Production BrainService composition supplies the trace-capable storage dependency."""
    monkeypatch.setattr(
        brain_core,
        "get_core_config",
        lambda: BrainConfig(consolidation=ConsolidationConfig(enabled=True)),
    )
    store = SqliteBrainStore(str(tmp_path / "brain-service-consolidation-trace.sqlite3"))
    service = BrainService(storage=store, consolidation_worker=_EnabledWorker())
    request = ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))

    run = await service.consolidation_coordinator.start(subject=engram_subject, request=request)

    assert run.status == "no_change"
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            "SELECT graph_run_id FROM execution_traces WHERE graph_run_id = ?",
            (str(run.run_id),),
        ).fetchone()
    assert row is not None
    assert row[0] == str(run.run_id)
