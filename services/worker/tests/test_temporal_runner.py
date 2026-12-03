"""Temporal poller startup behavior tests."""

from __future__ import annotations

from collections.abc import Callable
from typing import Awaitable
from unittest.mock import AsyncMock

import pytest
from contextunity.worker.config import EmbeddingEnrichmentConfig, WorkerConfig
from contextunity.worker.core.registry import WorkerRegistry
from contextunity.worker.schedules import ScheduleOverlap

pytestmark = pytest.mark.unit

_ScheduleCall = tuple[tuple[object, ...], dict[str, object]]


class _IdleWorker:
    async def run(self) -> None:
        return None


def _register_builtin_worker_modules(registry: WorkerRegistry) -> None:
    """Register the same enabled workflow modules used by the worker runtime."""
    from contextunity.worker.jobs import register_all

    register_all(registry)


def _stub_poller(
    monkeypatch: pytest.MonkeyPatch,
    *,
    registry: WorkerRegistry,
    cfg: WorkerConfig,
) -> list[_ScheduleCall]:
    import contextunity.worker.config as config
    from contextunity.worker.core import worker as worker_runtime

    recorded: list[_ScheduleCall] = []

    async def _create_schedule(*args: object, **kwargs: object) -> None:
        recorded.append((args, kwargs))

    create_schedule: Callable[..., Awaitable[None]] = _create_schedule
    monkeypatch.setattr(worker_runtime, "get_registry", lambda: registry)
    monkeypatch.setattr(worker_runtime, "get_temporal_client", AsyncMock(return_value=object()))
    monkeypatch.setattr(worker_runtime, "create_worker", AsyncMock(return_value=_IdleWorker()))
    monkeypatch.setattr("contextunity.worker.schedules.create_schedule", create_schedule)
    monkeypatch.setattr(config, "get_config", lambda: cfg)
    return recorded


@pytest.mark.asyncio
async def test_module_filtered_poller_does_not_register_unserved_embedding_schedule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A module-filtered worker must not create schedules for queues it will not poll."""
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    _register_builtin_worker_modules(registry)
    recorded = _stub_poller(
        monkeypatch,
        registry=registry,
        cfg=WorkerConfig(
            worker_tenants="tenant-a",
            worker_modules="",
            memory_synthesis_enabled=False,
            memory_synthesis_trigger_mode="admin",
            embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True, schedule_cron="*/5 * * * *"),
        ),
    )

    await worker_runtime.run_workers(modules=["memory-synthesis"])

    assert recorded == []


@pytest.mark.asyncio
async def test_scheduled_synthesis_registers_project_tenant_schedule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    _register_builtin_worker_modules(registry)
    recorded = _stub_poller(
        monkeypatch,
        registry=registry,
        cfg=WorkerConfig(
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

    assert len(recorded) == 1
    args, kwargs = recorded[0]
    assert args[1:5] == (
        "memory-synthesis-tenant-a",
        "MemorySynthesisWorkflow",
        "memory-synthesis",
        "0 * * * *",
    )
    assert kwargs["overlap"] is ScheduleOverlap.SKIP
    assert kwargs["args"] == [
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
    from contextunity.worker.core import worker as worker_runtime

    registry = WorkerRegistry()
    _register_builtin_worker_modules(registry)
    recorded = _stub_poller(
        monkeypatch,
        registry=registry,
        cfg=WorkerConfig(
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

    assert len(recorded) == 1
    assert recorded[0][1]["overlap"] is ScheduleOverlap.SKIP
    assert recorded[0][1]["args"] == [
        {
            "tenant_id": "tenant-a",
            "max_attempts": 3,
            "initial_backoff_seconds": 1.0,
        }
    ]
