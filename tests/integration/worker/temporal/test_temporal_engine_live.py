"""Worker Temporal runtime tests using the in-process WorkflowEnvironment."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core import ContextUnit
from contextunity.core.types import ContextUnitPayload, JsonValue
from contextunity.worker.core.temporal_client import pydantic_data_converter
from contextunity.worker.engines.temporal_engine import TemporalEngine
from contextunity.worker.jobs.embedding_enrichment_contracts import EmbeddingEnrichmentWorkflowRequest
from temporalio import workflow
from temporalio.client import Client
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import UnsandboxedWorkflowRunner, Worker

pytestmark = pytest.mark.integration


@workflow.defn(name="EmbeddingEnrichmentSweepWorkflow")
class _EmbeddingRequestProbe:
    @workflow.run
    async def run(self, request: EmbeddingEnrichmentWorkflowRequest) -> dict[str, object]:
        return {
            "status": "completed",
            "tenant_id": request.tenant_id,
            "max_attempts": request.max_attempts,
            "initial_backoff_seconds": request.initial_backoff_seconds,
        }


@workflow.defn(name="TemporalEngineCompletedStatusProbe")
class _CompletedStatusProbe:
    @workflow.run
    async def run(self) -> dict[str, object]:
        return {"status": "skipped", "tenant_id": "tenant-a", "reason": "disabled"}


def _connect_client(monkeypatch: pytest.MonkeyPatch, client: Client) -> TemporalEngine:
    async def connect_temporal_client(_: str) -> Client:
        return client

    monkeypatch.setattr("contextunity.worker.core.temporal_client.connect_temporal_client", connect_temporal_client)
    return TemporalEngine("temporal:7233")


def _schedule_payload(*, schedule_id: str) -> ContextUnitPayload:
    return {
        "schedule_id": schedule_id,
        "workflow_name": "MemorySynthesisWorkflow",
        "task_queue": "ignored-by-registered-workflow",
        "cron": "0 * * * *",
        "args": [],
    }


@pytest.mark.asyncio
async def test_embedding_start_uses_operator_retry_policy_and_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real Temporal worker receives the operator-owned request and queue."""
    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(embedding_enrichment=SimpleNamespace(max_attempts=3, initial_backoff_seconds=1.0)),
    )
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as environment:
        async with Worker(
            environment.client,
            task_queue="embedding-enrichment",
            workflows=[_EmbeddingRequestProbe],
            workflow_runner=UnsandboxedWorkflowRunner(),
        ):
            engine = _connect_client(monkeypatch, environment.client)
            unit = ContextUnit(payload={})

            started = await engine.start_workflow(
                unit=unit,
                workflow_type="EmbeddingEnrichmentSweepWorkflow",
                tenant_id="tenant-a",
                task_queue="caller-controlled",
                workflow_args=[{"tenant_id": "tenant-a"}],
            )

            assert started["workflow_id"] == f"tenant-a:platform:EmbeddingEnrichmentSweepWorkflow-{unit.unit_id}"
            assert isinstance(started["run_id"], str)
            assert started["status"] == "started"
            assert started["engine"] == "temporal"
            workflow_id = started["workflow_id"]
            assert isinstance(workflow_id, str)

            handle = environment.client.get_workflow_handle(workflow_id)
            await handle.result()

            assert await engine.get_task_status(workflow_id) == {
                "workflow_id": workflow_id,
                "status": "completed",
                "execution_status": "completed",
                "engine": "temporal",
                "result": {
                    "status": "completed",
                    "tenant_id": "tenant-a",
                    "max_attempts": 3,
                    "initial_backoff_seconds": 1.0,
                },
            }


@pytest.mark.asyncio
async def test_register_schedules_propagates_backend_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Temporal write failure is observable through the engine boundary."""

    async def _failing_create_schedule(
        client: Client,
        schedule_id: str,
        workflow: str,
        task_queue: str,
        cron: str,
        args: list[JsonValue] | None = None,
        workflow_id: str | None = None,
        overlap_skip: bool = False,
        created_schedule_ids: list[str] | None = None,
    ) -> str:
        _ = client, schedule_id, workflow, task_queue, cron, args, workflow_id, overlap_skip, created_schedule_ids
        raise RuntimeError("Temporal schedule write failed")

    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as environment:
        engine = _connect_client(monkeypatch, environment.client)
        monkeypatch.setattr("contextunity.worker.schedules.create_schedule", _failing_create_schedule)

        with pytest.raises(RuntimeError, match="Temporal schedule write failed"):
            await engine.register_schedules(
                project_id="project-a",
                tenant_id="tenant-a",
                schedules=[_schedule_payload(schedule_id="schedule-a")],
            )


@pytest.mark.asyncio
async def test_register_schedules_removes_created_schedules_after_later_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed batch does not leave schedules created earlier in the invocation."""
    deleted_schedule_ids: list[str] = []

    async def _create_schedule(
        client: Client,
        schedule_id: str,
        workflow: str,
        task_queue: str,
        cron: str,
        args: list[JsonValue] | None = None,
        workflow_id: str | None = None,
        overlap_skip: bool = False,
        created_schedule_ids: list[str] | None = None,
    ) -> str:
        _ = client, workflow, task_queue, cron, args, workflow_id, overlap_skip
        if schedule_id.endswith("schedule-b"):
            raise RuntimeError("Temporal schedule write failed")
        if created_schedule_ids is not None:
            created_schedule_ids.append(schedule_id)
        return schedule_id

    async def _delete_schedule(
        schedule_id: str,
        client: Client | None = None,
        temporal_host: str | None = None,
    ) -> bool:
        assert client is not None
        assert temporal_host is None
        deleted_schedule_ids.append(schedule_id)
        return True

    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as environment:
        engine = _connect_client(monkeypatch, environment.client)
        monkeypatch.setattr("contextunity.worker.schedules.create_schedule", _create_schedule)
        monkeypatch.setattr("contextunity.worker.schedules.delete_schedule", _delete_schedule)

        with pytest.raises(RuntimeError, match="Temporal schedule write failed"):
            await engine.register_schedules(
                project_id="project-a",
                tenant_id="tenant-a",
                schedules=[
                    _schedule_payload(schedule_id="schedule-a"),
                    _schedule_payload(schedule_id="schedule-b"),
                ],
            )

    assert deleted_schedule_ids == ["tenant-a:project-a:schedule-a"]


@pytest.mark.asyncio
async def test_register_schedules_preserves_primary_error_when_rollback_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rollback trouble is reported without replacing the failed create error."""

    async def _create_schedule(
        client: Client,
        schedule_id: str,
        workflow: str,
        task_queue: str,
        cron: str,
        args: list[JsonValue] | None = None,
        workflow_id: str | None = None,
        overlap_skip: bool = False,
        created_schedule_ids: list[str] | None = None,
    ) -> str:
        _ = client, workflow, task_queue, cron, args, workflow_id, overlap_skip
        if schedule_id.endswith("schedule-b"):
            raise RuntimeError("Temporal schedule write failed")
        assert created_schedule_ids is not None
        created_schedule_ids.append(schedule_id)
        return schedule_id

    async def _failed_delete_schedule(
        schedule_id: str,
        client: Client | None = None,
        temporal_host: str | None = None,
    ) -> bool:
        _ = schedule_id, client, temporal_host
        return False

    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as environment:
        engine = _connect_client(monkeypatch, environment.client)
        monkeypatch.setattr("contextunity.worker.schedules.create_schedule", _create_schedule)
        monkeypatch.setattr("contextunity.worker.schedules.delete_schedule", _failed_delete_schedule)

        with pytest.raises(RuntimeError, match="Temporal schedule write failed") as error_info:
            await engine.register_schedules(
                project_id="project-a",
                tenant_id="tenant-a",
                schedules=[
                    _schedule_payload(schedule_id="schedule-a"),
                    _schedule_payload(schedule_id="schedule-b"),
                ],
            )

    assert error_info.value.__notes__ == ["Schedule rollback failed for: tenant-a:project-a:schedule-a"]


@pytest.mark.asyncio
async def test_completed_status_returns_structured_domain_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as environment:
        async with Worker(
            environment.client,
            task_queue="temporal-engine-status",
            workflows=[_CompletedStatusProbe],
            workflow_runner=UnsandboxedWorkflowRunner(),
        ):
            engine = _connect_client(monkeypatch, environment.client)
            handle = await environment.client.start_workflow(
                _CompletedStatusProbe.run,
                id="workflow-1",
                task_queue="temporal-engine-status",
            )
            await handle.result()

            assert await engine.get_task_status("workflow-1") == {
                "workflow_id": "workflow-1",
                "status": "skipped",
                "execution_status": "completed",
                "engine": "temporal",
                "result": {"status": "skipped", "tenant_id": "tenant-a", "reason": "disabled"},
            }
