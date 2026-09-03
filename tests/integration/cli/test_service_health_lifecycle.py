"""Real gRPC unavailable-service evidence for the public CLI status command."""

from __future__ import annotations

import json
import socket
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from fnmatch import fnmatch
from types import MappingProxyType
from typing import Mapping
from uuid import UUID

import pytest
from contextunity.cli import config as cli_config
from contextunity.cli.main import app
from contextunity.core.config import SharedConfig
from typer.testing import CliRunner

_WORKER_HEALTH_SERVICE = "contextunity.worker.WorkerService"
_RUNTIME_ID = UUID("00000000-0000-4000-8000-000000000455")
_WORKER_REGISTRY_KEY = "contextunity:services:worker:default"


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

    def scan(self, *, cursor: int, match: str, count: int) -> tuple[int, list[str]]:
        self.scan_requests.append((cursor, match, count))
        return 0, [key for key in self.records if fnmatch(key, match)]

    def get(self, key: str) -> str | None:
        self.get_requests.append(key)
        return self.records.get(key)

    def close(self) -> None:
        self.close_calls += 1


@contextmanager
def _unhealthy_worker_endpoint() -> Generator[str, None, None]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        yield f"127.0.0.1:{port}"


def _config() -> SharedConfig:
    return SharedConfig.model_validate(
        {
            "local_mode": True,
            "redis": {"enabled": True, "url": "redis://temporary-registry:6379"},
        }
    )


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


def _install_registry_reader(monkeypatch: pytest.MonkeyPatch, registry: _TemporaryRegistryClient) -> None:
    monkeypatch.setattr(cli_config, "get_cli_config", _config)
    monkeypatch.setattr("contextunity.core.discovery.services.SyncRedisClient", registry)


@pytest.mark.integration
def test_status_json_projects_unhealthy_registered_service(monkeypatch: pytest.MonkeyPatch) -> None:
    with _unhealthy_worker_endpoint() as endpoint:
        registry = _TemporaryRegistryClient({_WORKER_REGISTRY_KEY: _worker_record(endpoint)})
        records_before = registry.records
        _install_registry_reader(monkeypatch, registry)
        result = CliRunner().invoke(app, ["status", "--json"])

    assert result.exit_code == 0
    assert registry.records is records_before
    assert registry.opened_urls == ["redis://temporary-registry:6379"]
    assert registry.scan_requests == [(0, "contextunity:services:*", 128)]
    assert registry.get_requests == [_WORKER_REGISTRY_KEY]
    assert registry.close_calls == 1
    payload = json.loads(result.stdout)
    assert len(payload) == 1
    assert (
        payload[0]["identity"]["service"],
        payload[0]["liveness"],
        payload[0]["degradation"],
    ) == ("worker", "unreachable", "unknown")
    assert payload[0]["signals"] == []
