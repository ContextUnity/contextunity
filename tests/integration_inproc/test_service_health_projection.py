"""In-process source → publisher → full-reader reconciliation."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID

import grpc
import pytest
from contextunity.core.config import SharedConfig
from contextunity.core.discovery import ServiceInfo
from contextunity.core.service_health import (
    ServiceDegradationSnapshot,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health import reader as reader_module
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.grpc import GRPC_HEALTH_SERVICE_NAMES, install_standard_health
from contextunity.core.service_health.publisher import ServiceDegradationPublisher
from contextunity.core.service_health.reader import ServiceHealthReader
from contextunity.core.service_health.redis import SnapshotReadResult
from contextunity.worker.jobs.memory_synthesis_preflight import (
    embedding_capability_degradation_transition,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_RUNTIME = UUID("00000000-0000-4000-8000-000000000455")
_WORKER_TARGET = ServiceHealthTarget(
    transport="grpc",
    health_service=GRPC_HEALTH_SERVICE_NAMES["worker"],
)
_IDENTITY = ServiceRuntimeIdentity(
    environment="local",
    service="worker",
    instance="default",
    runtime_id=_RUNTIME,
    target=_WORKER_TARGET,
)


class _MemoryStore:
    """In-memory snapshot store standing in for unavailable Redis."""

    def __init__(self) -> None:
        self.snapshot: ServiceDegradationSnapshot | None = None

    async def write_snapshot(self, snapshot: ServiceDegradationSnapshot) -> bool:
        self.snapshot = snapshot
        return True

    async def read_snapshot(self, _identity: ServiceRuntimeIdentity) -> SnapshotReadResult:
        if self.snapshot is None:
            return SnapshotReadResult.absent()
        return SnapshotReadResult.valid(self.snapshot)

    async def close(self) -> None:
        return None


@asynccontextmanager
async def _serving_worker() -> AsyncGenerator[int, None]:
    server = grpc.aio.server()
    lifecycle = install_standard_health(server, service="worker")
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    await lifecycle.set_serving()
    try:
        yield port
    finally:
        await server.stop(grace=0)


@pytest.mark.asyncio
async def test_worker_projection_reaches_reader_and_full_rescan_recovers_missed_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _MemoryStore()
    publisher = ServiceDegradationPublisher(
        identity=_IDENTITY,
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

    async def _store_factory(_config: ResolvedServiceDegradationConfig) -> _MemoryStore:
        return store

    monkeypatch.setattr(reader_module, "create_redis_degradation_store", _store_factory)

    active = embedding_capability_degradation_transition(
        {"enabled": True, "vector_backend_available": False, "status": "unavailable"}
    )
    recovered = embedding_capability_degradation_transition(
        {"enabled": True, "vector_backend_available": True, "status": "ready"}
    )
    assert active is not None and recovered is not None

    reader = ServiceHealthReader(config)
    try:
        async with _serving_worker() as port:
            row = ServiceInfo(
                service="worker",
                instance="default",
                endpoint=f"127.0.0.1:{port}",
                runtime_id=_RUNTIME,
                health_target=_WORKER_TARGET,
            )

            def _discover(
                service_type: str | None = None,
                tenant_id: str | None = None,
                redis_url: str | None = None,
                *,
                max_results: int | None = None,
            ) -> list[ServiceInfo]:
                return [row]

            monkeypatch.setattr(reader_module, "discover_services", _discover)

            assert await publisher.report(active)
            assert (await reader.read())[0].degradation == "active"

            assert await publisher.report(recovered)
            view = (await reader.read())[0]
            assert view.liveness == "serving"
            assert view.degradation == "recovered"
            assert view.signals == ()
    finally:
        await reader.aclose()
