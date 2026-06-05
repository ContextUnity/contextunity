"""Typed helpers isolating redis-py at the Shield boundary."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Protocol, runtime_checkable


@runtime_checkable
class _RedisExistsCallable(Protocol):
    def __call__(self, key: str, /) -> Awaitable[object]: ...


@runtime_checkable
class _RedisGetCallable(Protocol):
    def __call__(self, key: str, /) -> Awaitable[object]: ...


@runtime_checkable
class RedisExistsClient(Protocol):
    """Minimal Redis client surface for existence checks."""

    async def exists(self, key: str) -> int: ...


@runtime_checkable
class RedisGetClient(Protocol):
    """Minimal Redis client surface for string reads."""

    async def get(self, key: str) -> str | bytes | None: ...


class RedisWireClient:
    """Adapt a redis-py async client to typed Shield revocation helpers."""

    _client: object

    def __init__(self, client: object) -> None:
        self._client = client

    async def exists(self, key: str) -> int:
        exists_method = getattr(self._client, "exists", None)
        if not isinstance(exists_method, _RedisExistsCallable):
            return 0
        raw: object = await exists_method(key)
        if isinstance(raw, bool):
            return 0
        if isinstance(raw, int):
            return max(raw, 0)
        return 0

    async def get(self, key: str) -> str | bytes | None:
        get_method = getattr(self._client, "get", None)
        if not isinstance(get_method, _RedisGetCallable):
            return None
        raw: object = await get_method(key)
        if raw is None or isinstance(raw, (str, bytes)):
            return raw
        return None


async def redis_key_exists(client: RedisExistsClient, key: str) -> bool:
    """Return whether ``key`` exists in Redis."""
    count = await client.exists(key)
    return count > 0


async def redis_get_text(client: RedisGetClient, key: str) -> str | None:
    """Return a decoded string value for ``key``, if present."""
    value = await client.get(key)
    if isinstance(value, bytes):
        return value.decode()
    return value if isinstance(value, str) else None


__all__ = [
    "RedisExistsClient",
    "RedisGetClient",
    "RedisWireClient",
    "redis_get_text",
    "redis_key_exists",
]
