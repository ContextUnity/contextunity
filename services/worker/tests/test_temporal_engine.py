"""Temporal engine validation tests that do not require a Temporal runtime."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from functools import partial
from types import SimpleNamespace

import pytest
from contextunity.core import ContextUnit
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.exceptions import WorkerScheduleBusyError, WorkerValidationError
from contextunity.worker.engines.temporal_engine import TemporalEngine
from contextunity.worker.schedules import ScheduleRegistrationMode, registration_lock_id
from temporalio.api.workflowservice.v1 import DeleteScheduleRequest
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleOverlapPolicy,
    ScheduleUpdate,
)
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

pytestmark = pytest.mark.unit


def _schedule_payload(*, schedule_id: str) -> ContextUnitPayload:
    return {
        "schedule_id": schedule_id,
        "workflow_name": "MemorySynthesisWorkflow",
        "cron": "0 * * * *",
        "args": [],
    }


class _FakeScheduleHandle:
    def __init__(self, client: _FakeTemporalClient, schedule_id: str) -> None:
        self.client = client
        self.schedule_id = schedule_id

    async def update(self, callback: Callable[[object], ScheduleUpdate]) -> None:
        self.client.schedules[self.schedule_id] = callback(object()).schedule

    async def delete(self) -> None:
        raise AssertionError("registration must not use the retrying SDK handle delete")


class _FakeWorkflowService:
    def __init__(self, client: _FakeTemporalClient) -> None:
        self.client = client
        self.delete_calls: list[tuple[str, bool]] = []
        self.fail_after_first_delete = False
        self.first_delete_done = asyncio.Event()
        self.continue_first_delete = asyncio.Event()

    async def delete_schedule(self, request: DeleteScheduleRequest, *, retry: bool) -> None:
        self.delete_calls.append((request.schedule_id, retry))
        if self.client.fail_target_delete and not request.schedule_id.startswith(
            "__contextunity_worker_schedule_registration_lock__:"
        ):
            raise RuntimeError("injected rollback delete failure")
        del self.client.schedules[request.schedule_id]
        if not request.schedule_id.startswith("__contextunity_worker_schedule_registration_lock__:"):
            self.client.deleted_targets.append(request.schedule_id)
        if self.fail_after_first_delete and len(self.delete_calls) == 1:
            self.first_delete_done.set()
            await self.continue_first_delete.wait()
            raise TimeoutError("response lost after server delete")


class _FakeTemporalClient:
    namespace = "test-namespace"
    identity = "test-worker"

    def __init__(self) -> None:
        self.schedules: dict[str, Schedule] = {}
        self.deleted_targets: list[str] = []
        self.workflow_service = _FakeWorkflowService(self)
        self.hold_target_id: str | None = None
        self.hold_task: asyncio.Task[object] | None = None
        self.target_blocked = asyncio.Event()
        self.continue_target = asyncio.Event()
        self.fail_target = False
        self.timeout_after_target_create = False
        self.fail_target_delete = False
        self.uncertain_lock_acquire = False
        self.completed_runs: dict[str, str] = {}

    async def create_schedule(self, schedule_id: str, schedule: Schedule) -> None:
        if schedule_id in self.schedules:
            raise ScheduleAlreadyRunningError()
        if self.uncertain_lock_acquire and schedule_id.startswith(
            "__contextunity_worker_schedule_registration_lock__:"
        ):
            self.schedules[schedule_id] = schedule
            raise TimeoutError("response lost after server create")
        if schedule_id == self.hold_target_id and asyncio.current_task() is self.hold_task:
            self.target_blocked.set()
            await self.continue_target.wait()
            if self.fail_target:
                raise RPCError("server rejected schedule", RPCStatusCode.INVALID_ARGUMENT, b"")
        self.schedules[schedule_id] = schedule
        if schedule_id == self.hold_target_id and self.timeout_after_target_create:
            raise TimeoutError("response lost after target create")

    async def list_schedules(self) -> AsyncIterator[SimpleNamespace]:
        async def listing() -> AsyncIterator[SimpleNamespace]:
            for schedule_id in list(self.schedules):
                yield SimpleNamespace(id=schedule_id)

        return listing()

    def get_schedule_handle(self, schedule_id: str) -> _FakeScheduleHandle:
        return _FakeScheduleHandle(self, schedule_id)

    async def start_workflow(
        self,
        workflow_type: str,
        *,
        id: str,
        id_reuse_policy: WorkflowIDReusePolicy = WorkflowIDReusePolicy.ALLOW_DUPLICATE,
        **_options: object,
    ) -> SimpleNamespace:
        if id in self.completed_runs and id_reuse_policy is WorkflowIDReusePolicy.REJECT_DUPLICATE:
            raise WorkflowAlreadyStartedError(id, workflow_type, run_id=self.completed_runs[id])
        self.completed_runs[id] = f"run-{len(self.completed_runs) + 1}"
        return SimpleNamespace(id=id, result_run_id=self.completed_runs[id])

    def get_workflow_handle(self, workflow_id: str) -> SimpleNamespace:
        return SimpleNamespace(id=workflow_id, result_run_id=None)


def _engine_for(client: _FakeTemporalClient, monkeypatch: pytest.MonkeyPatch) -> TemporalEngine:
    engine = TemporalEngine("test-temporal")
    monkeypatch.setattr(engine, "_client", client)
    return engine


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
async def test_replayed_start_of_completed_workflow_reattaches_to_original_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = partial(
        _engine_for(_FakeTemporalClient(), monkeypatch).start_workflow,
        unit=ContextUnit(payload={}),
        workflow_type="MemorySynthesisWorkflow",
        tenant_id="tenant-a",
        task_queue="caller-controlled",
        workflow_args=[{"tenant_id": "tenant-a"}],
    )

    first = await start()

    assert await start() == {**first, "reattached": True}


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
@pytest.mark.parametrize(
    ("project_id", "tenant_id", "schedule_id"),
    [
        ("project:a", "tenant-a", "daily"),
        ("project-a", "tenant:a", "daily"),
        ("project-a", "tenant-a", "daily:other"),
    ],
)
async def test_register_schedules_rejects_ambiguous_identity_before_connecting(
    monkeypatch: pytest.MonkeyPatch, project_id: str, tenant_id: str, schedule_id: str
) -> None:
    async def unexpected_connection(_host: str) -> Client:
        raise AssertionError("ambiguous IDs must not reach Temporal")

    monkeypatch.setattr("contextunity.worker.core.temporal_client.connect_temporal_client", unexpected_connection)
    engine = TemporalEngine("test-temporal")
    with pytest.raises(WorkerValidationError, match="colon"):
        await engine.register_schedules(project_id, tenant_id, [_schedule_payload(schedule_id=schedule_id)])


@pytest.mark.asyncio
async def test_competing_engine_cannot_reconcile_schedule_during_failed_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A's rollback cannot delete a schedule B has just reconciled."""
    client = _FakeTemporalClient()
    first = _engine_for(client, monkeypatch)
    second = _engine_for(client, monkeypatch)
    client.hold_target_id = "tenant-a:project-a:fail"
    client.fail_target = True
    first_task = asyncio.create_task(
        first.register_schedules(
            "project-a", "tenant-a", [_schedule_payload(schedule_id="shared"), _schedule_payload(schedule_id="fail")]
        )
    )
    client.hold_task = first_task
    await asyncio.wait_for(client.target_blocked.wait(), timeout=2)

    lock_id = registration_lock_id("tenant-a", "project-a")
    assert client.schedules[lock_id].state.paused
    with pytest.raises(WorkerScheduleBusyError, match="already in progress"):
        await second.register_schedules("project-a", "tenant-a", [_schedule_payload(schedule_id="shared")])
    assert "tenant-a:project-a:shared" in client.schedules

    client.continue_target.set()
    with pytest.raises(WorkerValidationError, match="Temporal rejected schedule configuration"):
        await first_task
    assert "tenant-a:project-a:shared" not in client.schedules
    assert lock_id not in client.schedules
    assert client.workflow_service.delete_calls == [("tenant-a:project-a:shared", False), (lock_id, False)]

    assert await second.register_schedules("project-a", "tenant-a", [_schedule_payload(schedule_id="shared")]) == 1
    assert "tenant-a:project-a:shared" in client.schedules


@pytest.mark.asyncio
async def test_ambiguous_lock_release_never_deletes_successor_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeTemporalClient()
    client.workflow_service.fail_after_first_delete = True
    first = _engine_for(client, monkeypatch)
    second = _engine_for(client, monkeypatch)
    first_task = asyncio.create_task(
        first.register_schedules("project-a", "tenant-a", [_schedule_payload(schedule_id="first")])
    )
    await asyncio.wait_for(client.workflow_service.first_delete_done.wait(), timeout=2)

    client.hold_target_id = "tenant-a:project-a:second"
    second_task = asyncio.create_task(
        second.register_schedules("project-a", "tenant-a", [_schedule_payload(schedule_id="second")])
    )
    client.hold_task = second_task
    await asyncio.wait_for(client.target_blocked.wait(), timeout=2)
    lock_id = registration_lock_id("tenant-a", "project-a")
    assert lock_id in client.schedules

    client.workflow_service.continue_first_delete.set()
    with pytest.raises(WorkerScheduleBusyError, match="release is uncertain"):
        await first_task
    assert lock_id in client.schedules
    assert client.workflow_service.delete_calls == [(lock_id, False)]

    client.continue_target.set()
    assert await second_task == 1
    assert client.workflow_service.delete_calls == [(lock_id, False), (lock_id, False)]
    assert "tenant-a:project-a:first" in client.schedules
    assert "tenant-a:project-a:second" in client.schedules


@pytest.mark.asyncio
async def test_uncertain_lock_acquire_does_not_write_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeTemporalClient()
    client.uncertain_lock_acquire = True
    engine = _engine_for(client, monkeypatch)

    with pytest.raises(WorkerScheduleBusyError, match="state is uncertain"):
        await engine.register_schedules("project-a", "tenant-a", [_schedule_payload(schedule_id="target")])

    assert list(client.schedules) == [registration_lock_id("tenant-a", "project-a")]
    assert client.workflow_service.delete_calls == []


@pytest.mark.asyncio
async def test_existing_single_schedule_is_reconciled_under_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeTemporalClient()
    engine = _engine_for(client, monkeypatch)
    payload = _schedule_payload(schedule_id="single")

    assert await engine.register_schedules("project-a", "tenant-a", [payload]) == 1
    assert await engine.register_schedules("project-a", "tenant-a", [payload]) == 1

    lock_id = registration_lock_id("tenant-a", "project-a")
    assert list(client.schedules) == ["tenant-a:project-a:single"]
    assert client.workflow_service.delete_calls == [(lock_id, False), (lock_id, False)]
    assert client.deleted_targets == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        ("backend_error", TimeoutError),
        ("rejected", WorkerValidationError),
        ("rollback_failure", WorkerValidationError),
        ("cancellation", asyncio.CancelledError),
    ],
)
async def test_failed_registration_releases_lock_so_next_registration_proceeds(
    monkeypatch: pytest.MonkeyPatch, failure: str, expected_error: type[BaseException]
) -> None:
    client = _FakeTemporalClient()
    client.hold_target_id = "tenant-a:project-a:second"
    client.timeout_after_target_create = failure == "backend_error"
    client.fail_target = failure in {"rejected", "rollback_failure"}
    client.fail_target_delete = failure == "rollback_failure"
    engine = _engine_for(client, monkeypatch)
    batch = [_schedule_payload(schedule_id="first"), _schedule_payload(schedule_id="second")]
    task = asyncio.create_task(engine.register_schedules("project-a", "tenant-a", batch))
    client.hold_task = task
    await asyncio.wait_for(client.target_blocked.wait(), timeout=2)
    if failure == "cancellation":
        _ = task.cancel()
    else:
        client.continue_target.set()

    with pytest.raises(expected_error) as failed:
        await task

    lock_id = registration_lock_id("tenant-a", "project-a")
    assert lock_id not in client.schedules
    assert client.workflow_service.delete_calls[-1] == (lock_id, False)
    assert ("tenant-a:project-a:first" in client.schedules) is (failure == "rollback_failure")
    rollback_notes = [note for note in getattr(failed.value, "__notes__", []) if "rollback failed" in note]
    assert bool(rollback_notes) is (failure == "rollback_failure")

    client.hold_target_id = None
    client.fail_target_delete = False
    assert await engine.register_schedules("project-a", "tenant-a", batch) == 2
    assert lock_id not in client.schedules
    assert {"tenant-a:project-a:first", "tenant-a:project-a:second"} <= set(client.schedules)


@pytest.mark.asyncio
async def test_replace_deletes_absent_project_schedules_and_upsert_never_deletes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeTemporalClient()
    engine = _engine_for(client, monkeypatch)
    keep = _schedule_payload(schedule_id="keep")
    gone = _schedule_payload(schedule_id="gone")
    replace = ScheduleRegistrationMode.REPLACE

    assert await engine.register_schedules("project-a", "tenant-a", [keep, gone]) == 2
    assert await engine.register_schedules("project-ab", "tenant-a", [gone]) == 1
    assert await engine.register_schedules("project-a", "tenant-a", [keep]) == 1
    assert await engine.register_schedules("project-a", "tenant-a", []) == 0
    assert client.deleted_targets == []

    assert await engine.register_schedules("project-a", "tenant-a", [keep], replace) == 1
    assert client.deleted_targets == ["tenant-a:project-a:gone"]

    assert await engine.register_schedules("project-a", "tenant-a", [], replace) == 0
    assert client.deleted_targets == ["tenant-a:project-a:gone", "tenant-a:project-a:keep"]
    assert list(client.schedules) == ["tenant-a:project-ab:gone"]


@pytest.mark.asyncio
@pytest.mark.parametrize("task_queue", [None, "memory-synthesis", "tenant-a-tasks"])
async def test_declared_task_queue_must_match_registered_workflow_queue(
    monkeypatch: pytest.MonkeyPatch, task_queue: str | None
) -> None:
    client = _FakeTemporalClient()
    engine = _engine_for(client, monkeypatch)
    payload: ContextUnitPayload = {
        **_schedule_payload(schedule_id="daily"),
        "overlap": "buffer_one",
        "timezone": "Europe/Kyiv",
    }
    if task_queue is not None:
        payload["task_queue"] = task_queue

    if task_queue == "tenant-a-tasks":
        with pytest.raises(WorkerValidationError, match="registered workflow queue"):
            await engine.register_schedules("project-a", "tenant-a", [payload])
        assert client.schedules == {}
        return

    assert await engine.register_schedules("project-a", "tenant-a", [payload]) == 1
    schedule = client.schedules["tenant-a:project-a:daily"]
    assert isinstance(schedule.action, ScheduleActionStartWorkflow)
    assert schedule.action.task_queue == "memory-synthesis"
    assert schedule.spec.time_zone_name == "Europe/Kyiv"
    assert schedule.policy.overlap is ScheduleOverlapPolicy.BUFFER_ONE
