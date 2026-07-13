"""Temporal poller startup behavior tests."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from contextunity.worker.config import EmbeddingEnrichmentConfig, WorkerConfig
from contextunity.worker.core.registry import WorkerRegistry


@pytest.mark.asyncio
async def test_module_filtered_poller_does_not_register_unserved_embedding_schedule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A module-filtered worker must not create schedules for queues it will not poll."""
    import contextunity.worker.config as config
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    registry.register(name="orchestrator", queue="orchestrator", workflows=[], activities=[])
    registry.register(name="embedding-enrichment", queue="embedding-enrichment", workflows=[], activities=[])
    create_schedule = AsyncMock()

    class _Worker:
        async def run(self) -> None:
            return None

    monkeypatch.setattr(worker_runtime, "get_registry", lambda: registry)
    monkeypatch.setattr(worker_runtime, "get_temporal_client", AsyncMock(return_value=object()))
    monkeypatch.setattr(worker_runtime, "create_worker", AsyncMock(return_value=_Worker()))
    monkeypatch.setattr("contextunity.worker.schedules.create_schedule", create_schedule)
    monkeypatch.setattr(
        config,
        "get_config",
        lambda: WorkerConfig(
            worker_tenants="tenant-a",
            worker_modules="",
            memory_synthesis_enabled=False,
            memory_synthesis_trigger_mode="admin",
            embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True, schedule_cron="*/5 * * * *"),
        ),
    )

    await worker_runtime.run_workers(modules=["orchestrator"])

    create_schedule.assert_not_awaited()


@pytest.mark.asyncio
async def test_scheduled_synthesis_registers_project_tenant_schedule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextunity.worker.config as config
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    registry.register(name="memory-synthesis", queue="memory-synthesis", workflows=[], activities=[])
    create_schedule = AsyncMock()

    class _Worker:
        async def run(self) -> None:
            return None

    monkeypatch.setattr(worker_runtime, "get_registry", lambda: registry)
    monkeypatch.setattr(worker_runtime, "get_temporal_client", AsyncMock(return_value=object()))
    monkeypatch.setattr(worker_runtime, "create_worker", AsyncMock(return_value=_Worker()))
    monkeypatch.setattr("contextunity.worker.schedules.create_schedule", create_schedule)
    monkeypatch.setattr(
        config,
        "get_config",
        lambda: WorkerConfig(
            worker_tenants="tenant-a",
            worker_modules="",
            memory_synthesis_enabled=True,
            memory_synthesis_trigger_mode="scheduled",
            memory_synthesis_older_than_days=30,
            memory_synthesis_batch_size=100,
            memory_synthesis_schedule_cron="0 * * * *",
            embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True, schedule_cron="*/5 * * * *"),
        ),
    )

    await worker_runtime.run_workers(modules=["memory-synthesis"])

    create_schedule.assert_awaited_once()
    args = create_schedule.await_args.args
    assert args[1:5] == (
        "memory-synthesis-tenant-a",
        "MemorySynthesisWorkflow",
        "memory-synthesis",
        "0 * * * *",
    )
    assert create_schedule.await_args.kwargs["args"] == [
        {
            "tenant_id": "tenant-a",
            "trigger_mode": "scheduled",
            "older_than_days": 30,
            "batch_size": 100,
            "dry_run": False,
            "prune_blackboard": True,
        }
    ]


@pytest.mark.asyncio
async def test_embedding_schedule_uses_json_request_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Schedule persistence must not receive an in-process Pydantic object."""
    import contextunity.worker.config as config
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    registry.register(
        name="embedding-enrichment",
        queue="embedding-enrichment",
        workflows=[],
        activities=[],
    )
    create_schedule = AsyncMock()

    class _Worker:
        async def run(self) -> None:
            return None

    monkeypatch.setattr(worker_runtime, "get_registry", lambda: registry)
    monkeypatch.setattr(worker_runtime, "get_temporal_client", AsyncMock(return_value=object()))
    monkeypatch.setattr(worker_runtime, "create_worker", AsyncMock(return_value=_Worker()))
    monkeypatch.setattr("contextunity.worker.schedules.create_schedule", create_schedule)
    monkeypatch.setattr(
        config,
        "get_config",
        lambda: WorkerConfig(
            worker_tenants="tenant-a",
            worker_modules="",
            memory_synthesis_enabled=False,
            memory_synthesis_trigger_mode="admin",
            embedding_enrichment=EmbeddingEnrichmentConfig(
                enabled=True,
                schedule_cron="*/5 * * * *",
                max_attempts=3,
                initial_backoff_seconds=1.0,
            ),
        ),
    )

    await worker_runtime.run_workers(modules=["embedding-enrichment"])

    create_schedule.assert_awaited_once()
    assert create_schedule.await_args.kwargs["args"] == [
        {
            "tenant_id": "tenant-a",
            "max_attempts": 3,
            "initial_backoff_seconds": 1.0,
        }
    ]
