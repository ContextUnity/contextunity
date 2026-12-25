"""Loopback health peers, registry rows and snapshot store for ServiceHealthReader suites."""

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
    ServiceDegradationCode,
    ServiceDegradationSignal,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health import reader as reader_module
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.grpc import (
    GRPC_HEALTH_SERVICE_NAMES,
    StandardGrpcHealthLifecycle,
    install_standard_health,
)
from contextunity.core.service_health.redis import SnapshotReadResult

from tests.integration_inproc.loopback import serve_loopback

RUNTIME = UUID("00000000-0000-4000-8000-000000000455")
RUNTIME_B = UUID("00000000-0000-4000-8000-000000000456")
NOW = datetime(2026, 7, 20, 16, 0, tzinfo=UTC)
WORKER_TARGET = ServiceHealthTarget(transport="grpc", health_service=GRPC_HEALTH_SERVICE_NAMES["worker"])
IDENTITY = ServiceRuntimeIdentity(
    environment="local",
    service="worker",
    instance="default",
    runtime_id=RUNTIME,
    target=WORKER_TARGET,
)


def reader_config(*, degradation: bool = False) -> SharedConfig:
    payload: dict[str, object] = {
        "local_mode": True,
        "redis": {"enabled": True, "url": "redis://localhost:6379"},
    }
    if degradation:
        payload["service_degradation"] = {"enabled": True, "environment": "local"}
    return SharedConfig.model_validate(payload)


def registry_row(
    *,
    endpoint: str,
    instance: str = "default",
    runtime_id: UUID = RUNTIME,
    service: str = "worker",
    target: ServiceHealthTarget | None = None,
) -> ServiceInfo:
    return ServiceInfo(
        service=service,
        instance=instance,
        endpoint=endpoint,
        runtime_id=runtime_id,
        health_target=target or WORKER_TARGET,
    )


def degradation_signal() -> ServiceDegradationSignal:
    return ServiceDegradationSignal(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        first_observed_at=NOW,
        last_observed_at=NOW,
        count=1,
    )


def patch_discover(monkeypatch: pytest.MonkeyPatch, rows: list[ServiceInfo]) -> None:
    def discover(
        service_type: str | None = None,
        tenant_id: str | None = None,
        redis_url: str | None = None,
        *,
        max_results: int | None = None,
    ) -> list[ServiceInfo]:
        _ = service_type, tenant_id, redis_url, max_results
        return list(rows)

    monkeypatch.setattr(reader_module, "discover_services", discover)


def patch_discover_batches(monkeypatch: pytest.MonkeyPatch, batches: list[list[ServiceInfo]]) -> None:
    def discover(**_kwargs: object) -> list[ServiceInfo]:
        return list(batches.pop(0))

    monkeypatch.setattr(reader_module, "discover_services", discover)


@asynccontextmanager
async def serving_worker() -> AsyncGenerator[int]:
    """Serve a Worker whose official health is SERVING; yield its port."""
    lifecycles: list[StandardGrpcHealthLifecycle] = []

    def register(server: grpc.aio.Server) -> None:
        lifecycles.append(install_standard_health(server, service="worker"))

    async with serve_loopback(register) as address:
        await lifecycles[0].set_serving()
        yield int(address.rsplit(":", 1)[1])


class Store:
    def __init__(self, snapshots: list[SnapshotReadResult | Exception]) -> None:
        self.snapshots = snapshots

    async def read_snapshot(self, _identity: ServiceRuntimeIdentity) -> SnapshotReadResult:
        result = self.snapshots.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def close(self) -> None:
        return None


def patch_store(monkeypatch: pytest.MonkeyPatch, store: Store) -> None:
    async def factory(_config: ResolvedServiceDegradationConfig) -> Store:
        return store

    monkeypatch.setattr(reader_module, "create_redis_degradation_store", factory)
