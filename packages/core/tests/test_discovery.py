"""Public discover_services seam: tenant filter, malformed skip, isolated get failure."""

from __future__ import annotations

import fnmatch
import json

import pytest
from contextunity.core.config import ServiceConfigRegistry, SharedConfig, reset_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.discovery import discover_endpoints, discover_services
from contextunity.core.types import JsonDict, JsonValue

pytestmark = pytest.mark.unit


class FakeSyncRedis:
    """In-memory Redis stand-in at the SyncRedisClient network boundary."""

    def __init__(self, data: dict[str, str]) -> None:
        self._data = data
        self.closed = False

    def __call__(self, url: str) -> FakeSyncRedis:
        _ = url
        return self

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def keys(self, pattern: str) -> list[str]:
        return [key for key in self._data if fnmatch.fnmatch(key, pattern)]

    def close(self) -> None:
        self.closed = True


class _FailingGetRedis(FakeSyncRedis):
    def get(self, key: str) -> str | None:
        if key.endswith(":broken"):
            raise ConnectionError("one key failed")
        return super().get(key)


class _FailingConnectRedis:
    def __init__(self, url: str) -> None:
        raise ConnectionError(f"redis unavailable: {url}")


def _record(
    *,
    service: str,
    instance: str,
    endpoint: str,
    tenants: list[str],
    extra: JsonDict | None = None,
) -> str:
    tenant_values: list[JsonValue] = list(tenants)
    payload: JsonDict = {
        "endpoint": endpoint,
        "service": service,
        "instance": instance,
        "tenants": tenant_values,
    }
    if extra:
        payload.update(extra)
    return json.dumps(payload)


def _install_redis(monkeypatch: pytest.MonkeyPatch, client: object) -> None:
    monkeypatch.setattr("contextunity.core.discovery.services.SyncRedisClient", client)


@pytest.fixture
def registry() -> dict[str, str]:
    queues: list[JsonValue] = ["harvest", "gardener"]
    extra: JsonDict = {"queues": queues}
    return {
        "contextunity:services:brain:shared": _record(
            service="brain",
            instance="shared",
            endpoint="localhost:50051",
            tenants=[],
        ),
        "contextunity:services:brain:tenant_a": _record(
            service="brain",
            instance="tenant_a",
            endpoint="localhost:50053",
            tenants=["tenant_a"],
        ),
        "contextunity:services:brain:multi": _record(
            service="brain",
            instance="multi",
            endpoint="localhost:50054",
            tenants=["tenant_b", "tenant_c"],
        ),
        "contextunity:services:router:default": _record(
            service="router",
            instance="default",
            endpoint="localhost:50050",
            tenants=[],
        ),
        "contextunity:services:worker:default": _record(
            service="worker",
            instance="default",
            endpoint="localhost:7233",
            tenants=[],
            extra=extra,
        ),
        "contextunity:services:brain:broken": "not-json",
        "contextunity:services:brain:not-object": "[]",
        "contextunity:services:brain:empty": "",
        "contextunity:services:brain:bad-runtime": _record(
            service="brain",
            instance="bad-runtime",
            endpoint="localhost:50999",
            tenants=[],
            extra={"runtime_id": "not-a-uuid"},
        ),
    }


class TestDiscoverServices:
    @pytest.mark.parametrize(
        ("tenant_id", "expected_instances"),
        [
            ("tenant_a", {"shared", "tenant_a"}),
            ("tenant_b", {"shared", "multi"}),
        ],
    )
    def test_discover_brain_for_tenant(
        self,
        monkeypatch: pytest.MonkeyPatch,
        registry: dict[str, str],
        tenant_id: str,
        expected_instances: set[str],
    ) -> None:
        _install_redis(monkeypatch, FakeSyncRedis(registry))
        result = discover_services("brain", tenant_id=tenant_id, redis_url="redis://fake")
        assert {service.instance for service in result} == expected_instances
        assert all(item.service == "brain" for item in result)

    def test_discover_all_service_types(
        self,
        monkeypatch: pytest.MonkeyPatch,
        registry: dict[str, str],
    ) -> None:
        _install_redis(monkeypatch, FakeSyncRedis(registry))
        result = discover_services(redis_url="redis://fake")
        by_service = {item.service: item for item in result}
        assert set(by_service) == {"brain", "router", "worker"}
        instances = {item.instance for item in result}
        assert instances == {
            "shared",
            "tenant_a",
            "multi",
            "default",
        }
        assert "broken" not in instances
        assert "not-object" not in instances
        assert "empty" not in instances
        assert "bad-runtime" not in instances
        assert len(result) == 5
        worker = by_service["worker"]
        assert worker.endpoint == "localhost:7233"
        assert worker.metadata["queues"] == ["harvest", "gardener"]
        assert worker.tenants == []
        assert discover_endpoints("worker", redis_url="redis://fake") == {"default": "localhost:7233"}

    def test_discovery_isolates_one_get_failure_and_always_closes_client(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake = _FailingGetRedis(
            {
                "contextunity:services:brain:broken": "ignored",
                "contextunity:services:brain:healthy": _record(
                    service="brain",
                    instance="healthy",
                    endpoint="localhost:50051",
                    tenants=[],
                ),
            }
        )
        _install_redis(monkeypatch, fake)
        result = discover_services("brain", redis_url="redis://fake")
        assert [service.instance for service in result] == ["healthy"]
        assert fake.closed is True

    def test_discover_services_returns_empty_when_redis_unconfigured(self) -> None:
        reset_core_config()
        config = SharedConfig(redis=RedisConfig(enabled=False))
        try:
            ServiceConfigRegistry[SharedConfig](lambda: config).set(config)
            assert discover_services("brain") == []
        finally:
            reset_core_config()

    def test_discover_services_returns_empty_on_client_connect_failure(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _install_redis(monkeypatch, _FailingConnectRedis)
        assert discover_services("brain", redis_url="redis://fake") == []
