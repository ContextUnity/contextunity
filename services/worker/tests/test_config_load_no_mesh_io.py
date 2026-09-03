"""Worker config load must stay pure — mesh resolve only at process start."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from contextunity.core.config import reset_core_config as reset_shared_config
from contextunity.core.discovery.services import ServiceInfo
from contextunity.worker.config import load_config, reset_config, resolve_runtime_endpoints


@pytest.fixture(autouse=True)
def reset_worker_config() -> Iterator[None]:
    reset_config()
    reset_shared_config()
    yield
    reset_config()
    reset_shared_config()


def test_load_config_does_not_call_redis_discovery(
    monkeypatch: pytest.MonkeyPatch,
    reset_worker_config: None,
) -> None:
    monkeypatch.setenv("REDIS_ENABLED", "1")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    reset_config()
    reset_shared_config()

    def _forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("mesh resolve must not run during load_config")

    monkeypatch.setattr("contextunity.worker.config.resolve_runtime_endpoints", _forbidden)
    monkeypatch.setattr("contextunity.core.discovery.resolve_service_endpoint", _forbidden)
    cfg = load_config()

    assert cfg.brain_url == "localhost:50051"


def test_resolve_runtime_endpoints_uses_discovery(
    monkeypatch: pytest.MonkeyPatch,
    reset_worker_config: None,
) -> None:
    monkeypatch.setenv("REDIS_ENABLED", "1")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    reset_config()
    reset_shared_config()
    pure = load_config()

    def _discover(
        service_type: str | None = None,
        tenant_id: str | None = None,
        redis_url: str | None = None,
        *,
        max_results: int | None = None,
    ) -> list[ServiceInfo]:
        _ = service_type, tenant_id, redis_url, max_results
        return [
            ServiceInfo(
                service="brain",
                instance="shared",
                endpoint="mesh-brain:50051",
            )
        ]

    monkeypatch.setattr("contextunity.core.discovery.resolve.discover_services", _discover)
    resolved = resolve_runtime_endpoints(pure)

    assert resolved.brain_url == "mesh-brain:50051"
