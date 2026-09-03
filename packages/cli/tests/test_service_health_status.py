"""Public ``contextunity status --json`` service-health contract."""

from __future__ import annotations

import json
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatch
from types import MappingProxyType
from typing import Mapping, Protocol, runtime_checkable
from uuid import UUID

import grpc
import pytest
from contextunity.cli import config as cli_config
from contextunity.cli.main import app
from contextunity.core.config import SharedConfig
from contextunity.core.narrowing import object_attr
from contextunity.core.service_health import (
    ServiceDegradationCode,
    ServiceDegradationSignal,
    ServiceDegradationSnapshot,
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health import reader as reader_module
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.redis import SnapshotReadResult
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from typer.testing import CliRunner

_WORKER_HEALTH_SERVICE = "contextunity.worker.WorkerService"
_RUNTIME_ID = UUID("00000000-0000-4000-8000-000000000455")
_WORKER_REGISTRY_KEY = "contextunity:services:worker:default"


@runtime_checkable
class _HealthRegistrar(Protocol):
    def __call__(self, servicer: health.HealthServicer, server: grpc.Server) -> None: ...


@dataclass
class _TemporaryRegistryClient:
    """Read-only Redis registry opened by production ``discover_services``."""

    records: Mapping[str, str]
    opened_urls: list[str] = field(default_factory=list)
    scan_requests: list[tuple[int, str, int]] = field(default_factory=list)
    get_requests: list[str] = field(default_factory=list)
    close_calls: int = 0

    def __post_init__(self) -> None:
        self.records = MappingProxyType(dict(self.records))

    def __call__(self, url: str) -> _TemporaryRegistryClient:
        self.opened_urls.append(url)
        return self

    def scan(
        self,
        *,
        cursor: int,
        match: str,
        count: int,
    ) -> tuple[int, list[str]]:
        self.scan_requests.append((cursor, match, count))
        return 0, [key for key in self.records if fnmatch(key, match)]

    def get(self, key: str) -> str | None:
        self.get_requests.append(key)
        return self.records.get(key)

    def close(self) -> None:
        self.close_calls += 1


@dataclass
class _TemporarySnapshotStore:
    """Read-only degradation snapshot source for the actual health reader."""

    result: SnapshotReadResult
    read_identities: list[ServiceRuntimeIdentity] = field(default_factory=list)
    close_calls: int = 0

    async def read_snapshot(self, identity: ServiceRuntimeIdentity) -> SnapshotReadResult:
        self.read_identities.append(identity)
        return self.result

    async def close(self) -> None:
        self.close_calls += 1


@contextmanager
def _serving_worker() -> Generator[int, None, None]:
    server = grpc.server(ThreadPoolExecutor(max_workers=1))
    servicer = health.HealthServicer()
    registrar_candidate = object_attr(health_pb2_grpc, "add_HealthServicer_to_server")
    if not isinstance(registrar_candidate, _HealthRegistrar):
        raise TypeError("official gRPC health registrar has an invalid contract")
    registrar_candidate(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    servicer.set(_WORKER_HEALTH_SERVICE, health_pb2.HealthCheckResponse.SERVING)
    server.start()
    try:
        yield port
    finally:
        server.stop(grace=0).wait()


def _config(*, degradation: bool) -> SharedConfig:
    payload: dict[str, object] = {
        "local_mode": True,
        "redis": {"enabled": True, "url": "redis://temporary-registry:6379"},
    }
    if degradation:
        payload["service_degradation"] = {"enabled": True, "environment": "local"}
    return SharedConfig.model_validate(payload)


def _worker_record(endpoint: str) -> str:
    return json.dumps(
        {
            "endpoint": endpoint,
            "health_service": _WORKER_HEALTH_SERVICE,
            "instance": "default",
            "runtime_id": str(_RUNTIME_ID),
            "service": "worker",
            "tenants": [],
            "transport": "grpc",
        },
        sort_keys=True,
    )


def _install_registry_reader(
    monkeypatch: pytest.MonkeyPatch,
    registry: _TemporaryRegistryClient,
    *,
    config: SharedConfig,
    snapshot_store: _TemporarySnapshotStore | None = None,
) -> None:
    monkeypatch.setattr(cli_config, "get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.core.discovery.services.SyncRedisClient", registry)
    if snapshot_store is not None:

        async def _create_store(
            _projection: ResolvedServiceDegradationConfig,
        ) -> _TemporarySnapshotStore:
            return snapshot_store

        monkeypatch.setattr(reader_module, "create_redis_degradation_store", _create_store)


def _assert_registry_read(
    registry: _TemporaryRegistryClient,
    *,
    expected_keys: list[str],
) -> None:
    assert registry.opened_urls == ["redis://temporary-registry:6379"]
    assert registry.scan_requests == [(0, "contextunity:services:*", 128)]
    assert registry.get_requests == expected_keys
    assert registry.close_calls == 1


def test_status_json_reads_registered_worker_and_preserves_health_planes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 7, 20, 16, 0, tzinfo=UTC)
    identity = ServiceRuntimeIdentity(
        environment="local",
        service="worker",
        instance="default",
        runtime_id=_RUNTIME_ID,
        target=ServiceHealthTarget(transport="grpc", health_service=_WORKER_HEALTH_SERVICE),
    )
    signal = ServiceDegradationSignal(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        first_observed_at=now,
        last_observed_at=now,
        count=2,
    )
    snapshot_store = _TemporarySnapshotStore(
        SnapshotReadResult.valid(
            ServiceDegradationSnapshot(
                identity=identity,
                revision=1,
                updated_at=now,
                signals=(signal,),
            )
        )
    )
    with _serving_worker() as port:
        registry = _TemporaryRegistryClient({_WORKER_REGISTRY_KEY: _worker_record(f"127.0.0.1:{port}")})
        records_before = registry.records
        _install_registry_reader(
            monkeypatch,
            registry,
            config=_config(degradation=True),
            snapshot_store=snapshot_store,
        )

        result = CliRunner().invoke(app, ["status", "--json"])

    assert result.exit_code == 0
    assert registry.records is records_before
    _assert_registry_read(registry, expected_keys=[_WORKER_REGISTRY_KEY])
    assert snapshot_store.read_identities == [identity]
    assert snapshot_store.close_calls == 1
    assert json.loads(result.stdout) == [
        {
            "degradation": "active",
            "identity": {
                "environment": "local",
                "instance": "default",
                "runtime_id": str(_RUNTIME_ID),
                "service": "worker",
                "target": {
                    "health_path": None,
                    "health_service": _WORKER_HEALTH_SERVICE,
                    "transport": "grpc",
                },
            },
            "liveness": "serving",
            "signals": [
                {
                    "code": "brain.embedding.vector_backend_unavailable",
                    "component": "brain_embedding",
                    "count": 2,
                    "first_observed_at": "2026-07-20T16:00:00Z",
                    "last_observed_at": "2026-07-20T16:00:00Z",
                    "severity": "critical",
                }
            ],
        }
    ]


def test_status_json_projects_absent_and_unhealthy_registered_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = _TemporaryRegistryClient({})
    records_before = registry.records
    _install_registry_reader(monkeypatch, registry, config=_config(degradation=False))
    result = CliRunner().invoke(app, ["status", "--json"])

    assert result.exit_code == 0
    assert registry.records is records_before
    _assert_registry_read(registry, expected_keys=[])
    payload = json.loads(result.stdout)
    assert payload == []


def test_status_propagates_reader_failure_after_closing_reader_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_error = RuntimeError("health reader unavailable")
    closed: list[reader_module.ServiceHealthReader] = []

    async def _read(_self: reader_module.ServiceHealthReader) -> tuple[ServiceHealthView, ...]:
        raise expected_error

    async def _aclose(reader: reader_module.ServiceHealthReader) -> None:
        closed.append(reader)

    monkeypatch.setattr(reader_module.ServiceHealthReader, "read", _read)
    monkeypatch.setattr(reader_module.ServiceHealthReader, "aclose", _aclose)

    with pytest.raises(RuntimeError, match="health reader unavailable") as raised:
        CliRunner().invoke(app, ["status"], catch_exceptions=False)

    assert raised.value is expected_error
    assert len(closed) == 1
