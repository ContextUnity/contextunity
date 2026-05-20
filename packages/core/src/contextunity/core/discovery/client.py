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
        """Initialize the SyncRedisClient with a Redis connection URL.

        Args:
            url: The remote endpoint URL.

        Raises:
            RedisNotAvailable: If connection to the service is unavailable.
        """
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
        """Retrieve the string value associated with a key.

        Args:
            key: The Redis key to retrieve.

        Returns:
            str | None: The key value if it exists, otherwise None.
        """
        val = self._r.get(key)  # type: ignore[return-value]
        if val is None:
            return None
        return val if isinstance(val, str) else str(val)

    def keys(self, pattern: str) -> list[str]:
        """Find all keys matching the given pattern.

        Args:
            pattern: The glob-style pattern to search for (e.g., "service:*").

        Returns:
            list[str]: A list of matching key names.
        """
        result = self._r.keys(pattern)  # type: ignore[return-value]
        if not isinstance(result, list):
            return []
        return [item if isinstance(item, str) else str(item) for item in result]

    # ── passthrough mutations (types are fine in stubs) ──────────

    def set(self, key: str, value: str) -> None:
        """Store a string value in Redis.

        Args:
            key: The Redis key under which the value will be stored.
            value: The string value to store.
        """
        self._r.set(key, value)

    def setex(self, key: str, ttl: int, value: str) -> None:
        """Store a string value in Redis with a specified time-to-live expiration.

        Args:
            key: The Redis key under which the value will be stored.
            ttl: The expiration timeout in seconds.
            value: The string value to store.
        """
        self._r.setex(key, ttl, value)

    def delete(self, key: str) -> None:
        """Remove a key and its value from the Redis store.

        Args:
            key: The Redis key to delete.
        """
        self._r.delete(key)

    def close(self) -> None:
        """Close the underlying Redis client connection pool."""
        self._r.close()
