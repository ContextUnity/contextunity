"""Worker config load must stay pure — mesh resolve only at process start."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from contextunity.core.config import reset_core_config as reset_shared_config
from contextunity.worker.config import load_config, reset_config, resolve_runtime_endpoints


@pytest.fixture(autouse=True)
def _reset_worker_config() -> None:
    reset_config()
    reset_shared_config()
    yield
    reset_config()
    reset_shared_config()


def test_load_config_does_not_call_redis_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_ENABLED", "1")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    reset_config()
    reset_shared_config()

    with patch(
        "contextunity.core.discovery.resolve.discover_services",
        side_effect=AssertionError("discover_services must not run during load_config"),
    ):
        cfg = load_config()

    assert cfg.brain_url == "localhost:50051"


def test_resolve_runtime_endpoints_uses_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_ENABLED", "1")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    reset_config()
    reset_shared_config()
    pure = load_config()

    class _Svc:
        endpoint = "mesh-brain:50051"
        instance = "shared"

    with patch(
        "contextunity.core.discovery.resolve.discover_services",
        return_value=[_Svc()],
    ):
        resolved = resolve_runtime_endpoints(pure)

    assert resolved.brain_url == "mesh-brain:50051"
