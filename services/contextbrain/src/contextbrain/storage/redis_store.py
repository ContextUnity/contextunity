"""Redis storage backend for working memory and checkpoints.

Brain owns the Redis layer. All tenant-isolated cache key patterns
follow the design in ``plans/brain/agent_memory_system.md`` Section 8.

Key patterns:
    wm:{tenant_id}:{session_id}:{key}   → Working memory (TTL: 1hr)
    lg:{tenant_id}:{thread_id}:*        → LangGraph checkpoints (TTL: 24hr)
"""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Sentinel for lazy initialization
_pool: Any = None


def _get_pool(url: str) -> Any:
    """Get or create Redis connection pool (lazy singleton)."""
    global _pool
    if _pool is not None:
        return _pool

    try:
        import redis.asyncio as aioredis

        _pool = aioredis.from_url(
            url,
            decode_responses=True,
            socket_timeout=5.0,
        )
        logger.info("Redis pool created for Brain working memory")
        return _pool
    except ImportError:
        logger.error("redis[async] package not installed — pip install redis[async]")
        raise
    except Exception as e:
        logger.error("Failed to create Redis pool: %s", e)
        raise


class BrainRedisStore:
    """Redis operations for Brain working memory.

    Enforces tenant-isolated cache key patterns.
    """

    def __init__(self, redis_url: str, *, default_ttl: int = 3600) -> None:
        self._url = redis_url
        self._default_ttl = default_ttl
        self._pool: Any = None

    async def _redis(self) -> Any:
        """Get Redis connection (lazy init)."""
        if self._pool is None:
            self._pool = _get_pool(self._url)
        return self._pool

    # ── Working Memory ────────────────────────────────────────────

    def _wm_key(self, tenant_id: str, session_id: str, key: str) -> str:
        """Build tenant-isolated working memory key."""
        return f"wm:{tenant_id}:{session_id}:{key}"

    async def set_working_memory(
        self,
        tenant_id: str,
        session_id: str,
        key: str,
        value: Any,
        *,
        ttl: int | None = None,
    ) -> bool:
        """Store a value in working memory.

        Args:
            tenant_id: Tenant identifier for isolation.
            session_id: Session identifier.
            key: Memory key.
            value: Value to store (serialized to JSON).
            ttl: TTL in seconds (default: 1 hour).

        Returns:
            True if stored successfully.
        """
        r = await self._redis()
        cache_key = self._wm_key(tenant_id, session_id, key)
        serialized = json.dumps(value) if not isinstance(value, str) else value
        ttl = ttl or self._default_ttl

        await r.setex(cache_key, ttl, serialized)
        logger.debug("WM set: %s (TTL: %ds)", cache_key, ttl)
        return True

    async def get_working_memory(
        self,
        tenant_id: str,
        session_id: str,
        key: str,
    ) -> Any | None:
        """Retrieve a value from working memory.

        Returns:
            Deserialized value, or None if not found.
        """
        r = await self._redis()
        cache_key = self._wm_key(tenant_id, session_id, key)
        raw = await r.get(cache_key)

        if raw is None:
            return None

        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return raw

    async def delete_working_memory(
        self,
        tenant_id: str,
        session_id: str,
        key: str | None = None,
    ) -> int:
        """Delete working memory entries.

        Args:
            tenant_id: Tenant identifier.
            session_id: Session identifier.
            key: Optional specific key. If None, deletes all session keys.

        Returns:
            Number of keys deleted.
        """
        r = await self._redis()

        if key:
            cache_key = self._wm_key(tenant_id, session_id, key)
            return await r.delete(cache_key)

        # Delete all keys for this session
        pattern = self._wm_key(tenant_id, session_id, "*")
        keys = []
        async for k in r.scan_iter(match=pattern, count=100):
            keys.append(k)

        if keys:
            return await r.delete(*keys)
        return 0

    # ── LangGraph Checkpoints ─────────────────────────────────────

    def _lg_key(self, tenant_id: str, thread_id: str, suffix: str) -> str:
        """Build tenant-isolated LangGraph checkpoint key."""
        return f"lg:{tenant_id}:{thread_id}:{suffix}"

    async def save_checkpoint(
        self,
        tenant_id: str,
        thread_id: str,
        checkpoint_data: dict,
        *,
        ttl: int = 86400,
    ) -> bool:
        """Save a LangGraph checkpoint.

        Args:
            tenant_id: Tenant identifier.
            thread_id: LangGraph thread ID.
            checkpoint_data: Checkpoint data to store.
            ttl: TTL in seconds (default: 24 hours).
        """
        r = await self._redis()
        key = self._lg_key(tenant_id, thread_id, "checkpoint")
        await r.setex(key, ttl, json.dumps(checkpoint_data))
        return True

    async def load_checkpoint(
        self,
        tenant_id: str,
        thread_id: str,
    ) -> dict | None:
        """Load a LangGraph checkpoint.

        Returns:
            Checkpoint data dict, or None if not found.
        """
        r = await self._redis()
        key = self._lg_key(tenant_id, thread_id, "checkpoint")
        raw = await r.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    # ── Health Check ──────────────────────────────────────────────

    async def ping(self) -> bool:
        """Check Redis connectivity."""
        try:
            r = await self._redis()
            return await r.ping()
        except Exception:
            return False


__all__ = ["BrainRedisStore"]
