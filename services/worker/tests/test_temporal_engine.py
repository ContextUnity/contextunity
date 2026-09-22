"""Temporal engine validation tests that do not require a Temporal runtime."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core import ContextUnit
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.engines.temporal_engine import TemporalEngine
from temporalio.client import Client

pytestmark = pytest.mark.unit


def _schedule_payload(*, schedule_id: str) -> ContextUnitPayload:
    return {
        "schedule_id": schedule_id,
        "workflow_name": "MemorySynthesisWorkflow",
        "task_queue": "ignored-by-registered-workflow",
        "cron": "0 * * * *",
        "args": [],
    }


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
