"""Public behavioral tests for Brain's embedding cache."""

from __future__ import annotations

import fakeredis.aioredis
import pytest
import redis.asyncio as aioredis
from contextunity.core.config.models import RedisConfig

import contextunity.brain.service.embeddings.cache as embedding_cache_module
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.service.embeddings import EmbeddingCache


class _UnavailableRedis:
    """Protocol-faithful Redis boundary that fails one configured operation."""

    def __init__(self, failing_operation: str) -> None:
        self._failing_operation = failing_operation
        self._values: dict[str, str] = {}

    async def get(self, name: str) -> str | None:
        if self._failing_operation == "get":
            raise ConnectionError("Redis unavailable")
        return self._values.get(name)

    async def set(self, name: str, value: str, *, ex: int) -> bool:
        _ = ex
        if self._failing_operation == "set":
            raise ConnectionError("Redis unavailable")
        self._values[name] = value
        return True


def _cache_with_redis_client(monkeypatch: pytest.MonkeyPatch, client: object) -> EmbeddingCache:
    def from_url(url: str, **kwargs: object) -> object:
        assert url == "redis://cache.test/0"
        assert kwargs == {"decode_responses": True, "socket_connect_timeout": 2}
        return client

    monkeypatch.setattr(aioredis, "from_url", from_url)
    return EmbeddingCache(redis_url="redis://cache.test/0")


@pytest.mark.asyncio
async def test_cache_partitions_tenant_model_dimension_and_text() -> None:
    """One text cannot cross the configured embedding-vector spaces."""
    cache = EmbeddingCache()
    identity = "tenant-a:openai:text-embedding-3-small:3"
    vector = [0.1, 0.2, 0.3]

    await cache.put(identity, "customer profile", vector)

    assert await cache.get(identity, "customer profile") == vector
    assert await cache.get("tenant-b:openai:text-embedding-3-small:3", "customer profile") is None
    assert await cache.get("tenant-a:openai:text-embedding-3-large:3", "customer profile") is None
    assert await cache.get("tenant-a:openai:text-embedding-3-small:4", "customer profile") is None
    assert await cache.get(identity, "different customer profile") is None
    assert cache.stats == {
        "hits": 1,
        "misses": 4,
        "hit_rate": "20%",
        "memory_size": 1,
        "redis_available": False,
    }


@pytest.mark.asyncio
async def test_cache_keeps_a_snapshot_when_callers_mutate_vectors() -> None:
    """A caller cannot corrupt a future warm hit by mutating either list."""
    cache = EmbeddingCache()
    identity = "tenant-a:openai:text-embedding-3-small:3"
    expected = [0.1, 0.2, 0.3]
    submitted = list(expected)

    await cache.put(identity, "customer profile", submitted)
    submitted[0] = 9.9
    returned = await cache.get(identity, "customer profile")

    assert returned == expected
    assert returned is not None
    returned[1] = 8.8
    assert await cache.get(identity, "customer profile") == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("failing_operation", ["get", "set"])
async def test_cache_preserves_warm_vector_when_redis_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    failing_operation: str,
) -> None:
    """A Redis read or write failure leaves the public warm-cache result available."""
    cache = _cache_with_redis_client(monkeypatch, _UnavailableRedis(failing_operation))
    identity = "tenant-a:openai:text-embedding-3-small:3"
    expected = [0.1, 0.2, 0.3]

    await cache.put(identity, "customer profile", expected)

    assert await cache.get(identity, "customer profile") == expected


@pytest.mark.asyncio
async def test_memory_fallback_expires_after_a_redis_outage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Redis outage cannot keep a local warm vector beyond the cache TTL."""
    now = 1_000.0
    monkeypatch.setattr(embedding_cache_module.time, "monotonic", lambda: now)
    cache = _cache_with_redis_client(monkeypatch, _UnavailableRedis("get"))
    identity = "tenant-a:openai:text-embedding-3-small:3"
    expected = [0.1, 0.2, 0.3]

    await cache.put(identity, "customer profile", expected)
    now += EmbeddingCache.TTL_SECONDS - 1
    assert await cache.get(identity, "customer profile") == expected

    now += 1
    assert await cache.get(identity, "customer profile") is None
    assert cache.stats == {
        "hits": 1,
        "misses": 1,
        "hit_rate": "50%",
        "memory_size": 0,
        "redis_available": False,
    }


@pytest.mark.asyncio
async def test_cache_configured_with_redis_sets_expiration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public Redis configuration persists each vector with the cache TTL."""
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    cache = _cache_with_redis_client(monkeypatch, client)
    identity = "tenant-a:openai:text-embedding-3-small:3"

    await cache.put(identity, "customer profile", [0.1, 0.2, 0.3])

    key = EmbeddingCache.make_key(identity, "customer profile")
    assert await client.ttl(key) == EmbeddingCache.TTL_SECONDS
    assert await cache.get(identity, "customer profile") == [0.1, 0.2, 0.3]
    await client.aclose()


@pytest.mark.asyncio
async def test_cache_discards_vectors_after_public_core_config_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Core config changes invalidate old vectors and construct the new Redis policy."""
    configured_urls: list[str] = []

    def from_url(url: str, **kwargs: object) -> object:
        assert kwargs == {"decode_responses": True, "socket_connect_timeout": 2}
        configured_urls.append(url)
        return _UnavailableRedis("none")

    monkeypatch.setattr(aioredis, "from_url", from_url)
    set_core_config(BrainConfig(redis=RedisConfig(enabled=False)))
    try:
        first = embedding_cache_module.get_embedding_cache()
        await first.put("tenant-a:model:3", "customer profile", [0.1, 0.2, 0.3])

        reset_core_config()
        assert await first.get("tenant-a:model:3", "customer profile") is None
        set_core_config(BrainConfig(redis=RedisConfig(url="redis://cache.test/9")))
        second = embedding_cache_module.get_embedding_cache()

        assert second is not first
        assert await second.get("tenant-a:model:3", "customer profile") is None
        assert configured_urls == ["redis://cache.test/9"]
        assert second.stats["redis_available"] is True
    finally:
        reset_core_config()
