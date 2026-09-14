"""Temporal engine validation tests that do not require a Temporal runtime."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextUnit
from contextunity.core.consolidation import ConsolidationJob, ConsolidationRequest
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.config import ConsolidationCycleConfig, WorkerConfig, reset_config, set_config
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.engines.temporal_engine import TemporalEngine
from contextunity.worker.jobs.consolidation import ConsolidationWorkflowInput
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.exceptions import WorkflowAlreadyStartedError

pytestmark = pytest.mark.unit


class _ExistingWorkflowHandle:
    """Minimal Temporal handle returned after duplicate-start reattachment."""

    def __init__(self, workflow_id: str, run_id: str) -> None:
        self.id = workflow_id
        self.result_run_id = run_id


class _AlreadyStartedTemporalClient:
    """Deterministic duplicate-start client without a Temporal server."""

    def __init__(self) -> None:
        self.start_ids: list[str] = []
        self.start_args: list[list[object]] = []
        self.handled_ids: list[str] = []

    async def start_workflow(
        self,
        workflow_type: str,
        *,
        args: list[object],
        id: str,
        task_queue: str,
    ) -> _ExistingWorkflowHandle:
        _ = task_queue
        self.start_ids.append(id)
        self.start_args.append(args)
        raise WorkflowAlreadyStartedError(id, workflow_type, run_id="existing-temporal-run")

    def get_workflow_handle(self, workflow_id: str) -> _ExistingWorkflowHandle:
        self.handled_ids.append(workflow_id)
        return _ExistingWorkflowHandle(workflow_id, "handle-run-id")


class _TerminalWorkflowHandle:
    """Minimal Temporal handle exposing one terminal engine status."""

    def __init__(self, status: WorkflowExecutionStatus) -> None:
        self._status = status

    async def describe(self) -> object:
        return SimpleNamespace(status=self._status)


class _TerminalStatusTemporalClient:
    """Expose one terminal status without a Temporal runtime."""

    def __init__(self, status: WorkflowExecutionStatus) -> None:
        self._handle = _TerminalWorkflowHandle(status)

    def get_workflow_handle(self, workflow_id: str) -> _TerminalWorkflowHandle:
        _ = workflow_id
        return self._handle


def _schedule_payload(*, schedule_id: str) -> ContextUnitPayload:
    return {
        "schedule_id": schedule_id,
        "workflow_name": "MemorySynthesisWorkflow",
        "task_queue": "ignored-by-registered-workflow",
        "cron": "0 * * * *",
        "args": [],
    }


def _consolidation_payload() -> ContextUnitPayload:
    """Build the immutable Brain-issued payload admitted by ConsolidationWorkflow."""
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="tenant"),
    )
    job = ConsolidationJob(
        run_id=uuid4(),
        tenant_id="tenant-a",
        project_id="project-a",
        request=request,
        plan_digest=request.canonical_digest(),
    )
    return job.model_dump(mode="json")


@pytest.mark.asyncio
async def test_embedding_start_rejects_caller_retry_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(embedding_enrichment=SimpleNamespace(max_attempts=3, initial_backoff_seconds=1.0)),
    )
    engine = TemporalEngine("temporal:7233")

    with pytest.raises(WorkerValidationError, match="no caller-controlled settings"):
        await engine.start_workflow(
            unit=ContextUnit(payload={}),
            workflow_type="EmbeddingEnrichmentSweepWorkflow",
            tenant_id="tenant-a",
            task_queue="caller-controlled",
            workflow_args=[{"max_attempts": 10}],
        )


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_payload_tenant_mismatch() -> None:
    engine = TemporalEngine("temporal:7233")

    with pytest.raises(WorkerValidationError, match="authorized tenant"):
        await engine.start_workflow(
            unit=ContextUnit(payload={}),
            workflow_type="MemorySynthesisWorkflow",
            tenant_id="tenant-a",
            task_queue="caller-controlled",
            workflow_args=[{"tenant_id": "tenant-b"}],
        )


@pytest.mark.asyncio
async def test_temporal_duplicate_consolidation_identity_reattaches_existing_workflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stable owner UUID maps retried dispatch to one Temporal workflow id."""
    identity = UUID("11111111-1111-4111-8111-111111111111")
    client = _AlreadyStartedTemporalClient()
    engine = TemporalEngine("temporal:7233")

    async def connect_temporal_client(_: str) -> _AlreadyStartedTemporalClient:
        return client

    monkeypatch.setattr(
        "contextunity.worker.core.temporal_client.connect_temporal_client",
        connect_temporal_client,
    )
    set_config(
        WorkerConfig(
            worker_tenants="tenant-a",
            consolidation_cycle=ConsolidationCycleConfig(enabled=True, max_activity_attempts=3),
        )
    )
    try:
        result = await engine.start_workflow(
            unit=ContextUnit(payload={}),
            workflow_type="ConsolidationWorkflow",
            tenant_id="tenant-a",
            task_queue="caller-controlled",
            workflow_args=[_consolidation_payload()],
            resource_prefix="tenant-a:project-a:",
            workflow_identity=str(identity).upper(),
        )
    finally:
        reset_config()

    workflow_id = f"tenant-a:project-a:ConsolidationWorkflow-{identity}"
    assert client.start_ids == [workflow_id]
    assert len(client.start_args) == 1
    temporal_input = client.start_args[0][0]
    assert isinstance(temporal_input, ConsolidationWorkflowInput)
    assert temporal_input.max_activity_attempts == 3
    assert client.handled_ids == [workflow_id]
    assert result == {
        "workflow_id": workflow_id,
        "run_id": "existing-temporal-run",
        "status": "started",
        "engine": "temporal",
        "reattached": True,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("engine_status", "expected_status_name"),
    (
        (WorkflowExecutionStatus.CANCELED, "CANCELED"),
        (WorkflowExecutionStatus.TERMINATED, "TERMINATED"),
    ),
)
async def test_terminal_temporal_status_is_a_closed_worker_failure(
    monkeypatch: pytest.MonkeyPatch,
    engine_status: WorkflowExecutionStatus,
    expected_status_name: str,
) -> None:
    """Cancellation and termination never leave Brain waiting for a result."""
    engine = TemporalEngine("temporal:7233")
    assert engine_status.name == expected_status_name

    async def connect_temporal_client(_: str) -> _TerminalStatusTemporalClient:
        return _TerminalStatusTemporalClient(engine_status)

    monkeypatch.setattr(
        "contextunity.worker.core.temporal_client.connect_temporal_client",
        connect_temporal_client,
    )

    result = await engine.get_task_status("tenant-a:project-a:ConsolidationWorkflow-run")

    assert result == {
        "workflow_id": "tenant-a:project-a:ConsolidationWorkflow-run",
        "status": "failed",
        "engine": "temporal",
        "error": "workflow_failed",
    }


@pytest.mark.asyncio
async def test_register_schedules_rejects_malformed_batch_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One malformed schedule rejects the whole batch before any backend mutation."""

    async def _unexpected_connection(_: str) -> Client:
        raise AssertionError("malformed schedules must not connect to Temporal")

    monkeypatch.setattr("contextunity.worker.core.temporal_client.connect_temporal_client", _unexpected_connection)
    engine = TemporalEngine("temporal:7233")

    with pytest.raises(WorkerValidationError, match="schedule"):
        schedules: list[ContextUnitPayload] = [
            _schedule_payload(schedule_id="valid"),
            {"schedule_id": "malformed"},
        ]
        await engine.register_schedules(
            project_id="project-a",
            tenant_id="tenant-a",
            schedules=schedules,
        )


@pytest.mark.asyncio
async def test_register_schedules_rejects_consolidation_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Consolidation may enter Worker only through Brain's durable run path."""

    async def _unexpected_connection(_: str) -> Client:
        raise AssertionError("rejected consolidation schedules must not connect to Temporal")

    monkeypatch.setattr("contextunity.worker.core.temporal_client.connect_temporal_client", _unexpected_connection)
    engine = TemporalEngine("temporal:7233")
    schedules: list[ContextUnitPayload] = [
        {
            "schedule_id": "consolidation",
            "workflow_name": "ConsolidationWorkflow",
            "task_queue": "consolidation",
            "cron": "0 * * * *",
            "args": [_consolidation_payload()],
        }
    ]

    with pytest.raises(WorkerValidationError, match="started through Brain"):
        await engine.register_schedules(
            project_id="project-a",
            tenant_id="tenant-a",
            schedules=schedules,
        )
