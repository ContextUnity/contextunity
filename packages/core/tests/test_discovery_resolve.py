"""Public resolve_service_endpoint seam: Redis on/off fallback and explicit config."""

from __future__ import annotations

import fnmatch
import json
from collections.abc import Callable, Iterator, Mapping

import pytest
from contextunity.core.config import ServiceConfigRegistry, SharedConfig, reset_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.discovery.resolve import resolve_service_endpoint
from contextunity.core.discovery.services import ServiceInfo

pytestmark = pytest.mark.unit

InstallConfig = Callable[[SharedConfig], None]

_SHIELD_DEFAULT = "localhost:50054"
_SHIELD_DISCOVERED = "redis-shield:50054"
_SHIELD_CONFIGURED = "configured-shield:50054"
_REDIS_URL = "redis://localhost:6379/0"


class _MemorySyncRedis:
    """In-memory SyncRedisClient stand-in at the network boundary."""

    def __init__(self, data: Mapping[str, str]) -> None:
        self._data = dict(data)

    def __call__(self, url: str) -> _MemorySyncRedis:
        _ = url
        return self

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def keys(self, pattern: str) -> list[str]:
        return [key for key in self._data if fnmatch.fnmatch(key, pattern)]

    def close(self) -> None:
        return None


class _UnavailableSyncRedis:
    def __init__(self, url: str) -> None:
        raise ConnectionError(url)


def _raise_discover_services(
    service_type: str | None = None,
    tenant_id: str | None = None,
    redis_url: str | None = None,
    *,
    max_results: int | None = None,
) -> list[ServiceInfo]:
    _ = (service_type, tenant_id, redis_url, max_results)
    raise RuntimeError("discovery unavailable")


def _record(*, endpoint: str, instance: str, tenants: list[str]) -> str:
    return json.dumps(
        {
            "endpoint": endpoint,
            "service": "shield",
            "instance": instance,
            "tenants": tenants,
        }
    )


_SHIELD_SHARED = {
    "contextunity:services:shield:shared": _record(
        endpoint=_SHIELD_DISCOVERED,
        instance="shared",
        tenants=[],
    )
}

_SHIELD_TENANTS = {
    "contextunity:services:shield:other": _record(
        endpoint="other-shield:1",
        instance="other",
        tenants=["tenant_b"],
    ),
    "contextunity:services:shield:mine": _record(
        endpoint="mine-shield:1",
        instance="mine",
        tenants=["tenant_a"],
    ),
}


@pytest.fixture
def install_config() -> Iterator[InstallConfig]:
    reset_core_config()

    def _install(config: SharedConfig) -> None:
        ServiceConfigRegistry[SharedConfig](lambda: config).set(config)

    try:
        yield _install
    finally:
        reset_core_config()


@pytest.mark.parametrize(
    (
        "redis",
        "configured_host",
        "default_host",
        "tenant_id",
        "records",
        "client",
        "discover_raises",
        "expected",
    ),
    [
        (
            RedisConfig(enabled=False),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            None,
            _SHIELD_SHARED,
            "memory",
            False,
            _SHIELD_DEFAULT,
        ),
        (
            RedisConfig(enabled=True, url=""),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            None,
            _SHIELD_SHARED,
            "memory",
            False,
            _SHIELD_DEFAULT,
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            None,
            _SHIELD_SHARED,
            "memory",
            False,
            _SHIELD_DISCOVERED,
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            None,
            {},
            "memory",
            False,
            _SHIELD_DEFAULT,
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            None,
            {},
            "unavailable",
            False,
            _SHIELD_DEFAULT,
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            None,
            _SHIELD_SHARED,
            "none",
            True,
            _SHIELD_DEFAULT,
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            "",
            "",
            None,
            {},
            "memory",
            False,
            "",
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            _SHIELD_CONFIGURED,
            _SHIELD_DEFAULT,
            None,
            _SHIELD_SHARED,
            "memory",
            False,
            _SHIELD_CONFIGURED,
        ),
        (
            RedisConfig(enabled=True, url=_REDIS_URL),
            _SHIELD_DEFAULT,
            _SHIELD_DEFAULT,
            "tenant_a",
            _SHIELD_TENANTS,
            "memory",
            False,
            "mine-shield:1",
        ),
    ],
    ids=(
        "redis_disabled_uses_default",
        "redis_enabled_without_url_uses_default",
        "redis_enabled_uses_discovered",
        "redis_empty_registry_falls_back",
        "redis_connect_failure_falls_back",
        "discover_raise_falls_back",
        "unavailable_without_default_is_empty",
        "explicit_configured_host_wins",
        "tenant_filter_skips_non_matching",
    ),
)
def test_resolve_service_endpoint_redis_on_off_fallback(
    monkeypatch: pytest.MonkeyPatch,
    install_config: InstallConfig,
    redis: RedisConfig,
    configured_host: str,
    default_host: str,
    tenant_id: str | None,
    records: Mapping[str, str],
    client: str,
    discover_raises: bool,
    expected: str,
) -> None:
    install_config(SharedConfig(redis=redis))
    if client == "memory":
        monkeypatch.setattr(
            "contextunity.core.discovery.services.SyncRedisClient",
            _MemorySyncRedis(records),
        )
    elif client == "unavailable":
        monkeypatch.setattr(
            "contextunity.core.discovery.services.SyncRedisClient",
            _UnavailableSyncRedis,
        )
    if discover_raises:
        monkeypatch.setattr(
            "contextunity.core.discovery.resolve.discover_services",
            _raise_discover_services,
        )
    endpoint = resolve_service_endpoint(
        "shield",
        configured_host=configured_host,
        default_host=default_host,
        tenant_id=tenant_id,
    )
    assert endpoint == expected
