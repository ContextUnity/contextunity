"""CU-455 in-process source → publisher → full-reader reconciliation."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from contextunity.core.config import SharedConfig
from contextunity.core.discovery import ServiceInfo
from contextunity.core.service_health import (
    ServiceDegradationSnapshot,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health import reader as reader_module
from contextunity.core.service_health.publisher import ServiceDegradationPublisher
from contextunity.core.service_health.reader import ServiceHealthReader
from contextunity.core.service_health.redis import SnapshotReadResult
from contextunity.worker.jobs.memory_synthesis_preflight import (
    embedding_capability_degradation_transition,
)


class _MemoryStore:
    snapshot: ServiceDegradationSnapshot | None = None

    async def write_snapshot(self, snapshot: ServiceDegradationSnapshot) -> bool:
        self.snapshot = snapshot
        return True

    async def read_snapshot(self, _identity: ServiceRuntimeIdentity) -> SnapshotReadResult:
        if self.snapshot is None:
            return SnapshotReadResult.absent()
        return SnapshotReadResult.valid(self.snapshot)

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_worker_projection_reaches_reader_and_full_rescan_recovers_missed_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = ServiceRuntimeIdentity(
        environment="local",
        service="worker",
        instance="default",
        runtime_id=UUID("00000000-0000-4000-8000-000000000455"),
        target=ServiceHealthTarget(
            transport="grpc",
            health_service="contextunity.worker.WorkerService",
        ),
    )
    row = ServiceInfo(
        service="worker",
        instance="default",
        endpoint="127.0.0.1:50052",
        runtime_id=identity.runtime_id,
        health_target=identity.target,
    )
    store = _MemoryStore()
    publisher = ServiceDegradationPublisher(
        identity=identity,
        store=store,
        max_active_signals=16,
        clock=lambda: datetime(2026, 7, 20, 17, 0, tzinfo=UTC),
    )
    config = SharedConfig.model_validate(
        {
            "local_mode": True,
            "redis": {"enabled": True, "url": "redis://localhost:6379"},
            "service_degradation": {"enabled": True, "environment": "local"},
        }
    )
    monkeypatch.setattr(reader_module, "discover_services", lambda **_kwargs: [row])

    async def _store_factory(_config: object) -> _MemoryStore:
        return store

    monkeypatch.setattr(reader_module, "create_redis_degradation_store", _store_factory)
    reader = ServiceHealthReader(config)
    reader._probe = AsyncMock(return_value="serving")

    active = embedding_capability_degradation_transition(
        {"enabled": True, "vector_backend_available": False, "status": "unavailable"}
    )
    assert active is not None and await publisher.report(active)
    assert (await reader.read())[0].degradation == "active"

    recovered = embedding_capability_degradation_transition(
        {"enabled": True, "vector_backend_available": True, "status": "ready"}
    )
    assert recovered is not None and await publisher.report(recovered)
    # No hint is delivered here: the next bounded full read still reconciles recovery.
    view = (await reader.read())[0]
    assert view.liveness == "serving"
    assert view.degradation == "recovered"
    assert view.signals == ()
