"""Config load must stay pure — no Redis/mesh I/O on get_core_config/load_config."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import patch

import pytest
from contextunity.core.config import reset_core_config as reset_shared_config

from contextunity.router.core.config import (
    load_config,
    reset_core_config,
    resolve_runtime_endpoints,
)


@pytest.fixture(autouse=True)
def reset_router_config() -> Iterator[None]:
    reset_core_config()
    reset_shared_config()
    yield
    reset_core_config()
    reset_shared_config()


def test_load_config_does_not_call_redis_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit/config parse must not open Redis even when redis.enabled would be true."""
    monkeypatch.setenv("REDIS_ENABLED", "1")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    reset_core_config()
    reset_shared_config()

    with patch(
        "contextunity.core.discovery.resolve.discover_services",
        side_effect=AssertionError("discover_services must not run during load_config"),
    ):
        cfg = load_config()

    assert cfg.brain_url == "localhost:50051"
    assert cfg.worker_url == "localhost:50052"
    assert cfg.shield_url == ""


def test_resolve_runtime_endpoints_uses_discovery_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REDIS_ENABLED", "1")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    reset_core_config()
    reset_shared_config()
    pure = load_config()

    class _Svc:
        def __init__(self, endpoint: str) -> None:
            self.endpoint = endpoint
            self.instance = "shared"

    def _discover(*, service_type: str, tenant_id: str | None = None) -> list[_Svc]:
        assert tenant_id is None
        return [_Svc(f"mesh-{service_type}:9")]

    with patch(
        "contextunity.core.discovery.resolve.discover_services",
        side_effect=_discover,
    ):
        resolved = resolve_runtime_endpoints(pure)

    assert resolved.brain_url == "mesh-brain:9"
    assert resolved.worker_url == "mesh-worker:9"
    assert resolved.shield_url == "mesh-shield:9"


pytestmark = pytest.mark.unit


pytestmark = pytest.mark.ordinary
