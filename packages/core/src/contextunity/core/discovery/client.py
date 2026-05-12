"""Typed Redis client adapter for discovery operations.

The ``redis-py`` stubs type ``.get()`` as ``Awaitable[Any] | Any`` because
the ``Redis`` class unifies sync and async.  This adapter narrows the return
types so all downstream code receives clean ``str | None`` and ``list[str]``
without any ``# type: ignore`` leaking beyond this file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..exceptions import RedisConnectionError, RedisNotAvailable

if TYPE_CHECKING:
    import redis

__all__ = ["RedisConnectionError", "RedisNotAvailable", "SyncRedisClient"]


class SyncRedisClient:
    """Typed sync Redis client with ``decode_responses=True``.

    Wraps ``redis.Redis`` and exposes only the methods used by discovery,
    with accurate return types.  The two ``# type: ignore`` comments below
    are the **only** place in the codebase that suppresses Redis stub errors.
    """

    def __init__(self, url: str) -> None:
        try:
            import redis as _redis
        except ImportError as exc:
            raise RedisNotAvailable from exc
        self._r: redis.Redis = _redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )

    # ── typed accessors ──────────────────────────────────────────

    def get(self, key: str) -> str | None:
        """GET a key.  Returns ``str`` (decode_responses) or ``None``."""
        val = self._r.get(key)  # type: ignore[return-value]
        if val is None:
            return None
        return val if isinstance(val, str) else str(val)

    def keys(self, pattern: str) -> list[str]:
        """KEYS matching *pattern*.  Returns ``list[str]``."""
        result = self._r.keys(pattern)  # type: ignore[return-value]
        if not isinstance(result, list):
            return []
        return [item if isinstance(item, str) else str(item) for item in result]

    # ── passthrough mutations (types are fine in stubs) ──────────

    def set(self, key: str, value: str) -> None:
        self._r.set(key, value)

    def setex(self, key: str, ttl: int, value: str) -> None:
        self._r.setex(key, ttl, value)

    def delete(self, key: str) -> None:
        self._r.delete(key)

    def close(self) -> None:
        self._r.close()
