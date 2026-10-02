"""Token revocation store — instant token invalidation.
Uses Redis SET for O(1) lookup. Revoked tokens are automatically cleaned up
after their TTL expires (they'd naturally expire anyway).
This module lives in contextunity.shield (Pro) because it requires Redis.
contextunity.core provides the `revocation_id` field on ContextToken.
Usage:
    store = RevocationStore(redis_url="redis://localhost:6379/0")
    await store.revoke("rev-XYZ789", ttl=3600)
    is_revoked = await store.is_revoked("rev-XYZ789")
"""

from __future__ import annotations

import math
import time

from contextunity.core import get_contextunit_logger
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.redis_access import RedisWireClient, redis_get_text, redis_key_exists
from redis.asyncio import Redis

logger = get_contextunit_logger(__name__)

# Redis key prefix for revocation entries
REVOCATION_KEY_PREFIX = "contextunity:revoked"

# Redis key prefix for per-project revoke-all epoch watermarks. Must match the
# literal used in contextunity.core.security.backend_resolver.is_token_revoked
# (core cannot import this package, so the prefix is duplicated there).
EPOCH_KEY_PREFIX = "contextunity:epoch"


class RevocationStore:
    """Redis-backed token revocation store.

    Provides O(1) check for revoked tokens. Entries auto-expire
    after the token's TTL (no manual cleanup needed).

    Args:
        redis_url: Redis connection URL.
        key_prefix: Redis key prefix (default: contextunity:revoked).
        socket_connect_timeout: Connection timeout in seconds.
    """

    _redis_url: str
    _key_prefix: str
    _socket_connect_timeout: int
    _redis: Redis | None

    def __init__(
        self,
        *,
        redis_url: str = "redis://localhost:6379/0",
        key_prefix: str = REVOCATION_KEY_PREFIX,
        socket_connect_timeout: int = 5,
    ) -> None:
        """Configure lazy Redis access for revocation and epoch keys.

        Args:
            redis_url: Redis connection URL.
            key_prefix: Prefix for individual token revocation entries.
            socket_connect_timeout: Connection timeout in seconds.
        """
        self._redis_url = redis_url
        self._key_prefix = key_prefix
        self._socket_connect_timeout = socket_connect_timeout
        self._redis = None

    async def _get_redis(self) -> Redis:
        """Lazy Redis connection."""
        if self._redis is None:
            try:
                import redis.asyncio as aioredis
            except ImportError:
                raise ImportError("RevocationStore requires redis[async]. Install with: pip install redis[async]")
            self._redis = aioredis.from_url(
                self._redis_url,
                decode_responses=True,
                socket_connect_timeout=self._socket_connect_timeout,
            )
        return self._redis

    async def revoke(
        self,
        revocation_id: str,
        *,
        ttl: int = 3600,
        reason: str = "",
    ) -> None:
        """Revoke a token by its revocation_id.

        Args:
            revocation_id: Token's revocation identifier.
            ttl: How long to keep the revocation entry (seconds).
                 Should match or exceed the token's remaining TTL.
            reason: Human-readable reason for revocation (audit).
        """
        r = await self._get_redis()
        key = f"{self._key_prefix}:{revocation_id}"
        await r.set(key, reason or "revoked", ex=ttl)
        logger.info(
            "Token revoked: %s (ttl=%ds, reason=%s)",
            revocation_id,
            ttl,
            reason or "unspecified",
        )

    async def is_revoked(self, revocation_id: str) -> bool:
        """Check if a token is revoked.

        O(1) Redis GET — safe to call on every request.

        Args:
            revocation_id: Token's revocation identifier.

        Returns:
            True if revoked, False otherwise.
        """
        if not revocation_id:
            return False
        r = await self._get_redis()
        key = f"{self._key_prefix}:{revocation_id}"
        return await redis_key_exists(RedisWireClient(r), key)

    async def revoke_batch(
        self,
        revocation_ids: list[str],
        *,
        ttl: int = 3600,
        reason: str = "",
    ) -> int:
        """Revoke multiple tokens at once.

        Args:
            revocation_ids: List of revocation identifiers.
            ttl: TTL for all entries.
            reason: Shared reason for all revocations.

        Returns:
            Number of tokens revoked.
        """
        if not revocation_ids:
            return 0
        r = await self._get_redis()
        pipe = r.pipeline()
        for rev_id in revocation_ids:
            key = f"{self._key_prefix}:{rev_id}"
            _ = pipe.set(key, reason or "revoked", ex=ttl)
        _ = await pipe.execute()
        logger.info(
            "Batch revoked %d tokens (reason=%s)",
            len(revocation_ids),
            reason or "unspecified",
        )
        return len(revocation_ids)

    async def bump_project_epoch(self, project_id: str, *, at: float | None = None) -> float:
        """Bump a project's revoke-all epoch watermark.

        Any session token whose embedded issue time is before this timestamp
        is treated as revoked by ``is_token_revoked`` (which reads the same
        key) — an O(1) "revoke all outstanding session tokens for this
        project" without enumerating individual tokens or rotating keys.

        No TTL: the watermark must outlive every outstanding token it needs
        to invalidate, and session tokens are always short-lived relative to
        Redis retention. A single small key per project is negligible cost.

        Args:
            project_id: Project whose session tokens should be invalidated.
            at: Epoch timestamp to set (defaults to ``time.time()``).

        Returns:
            The epoch timestamp that was set.
        """
        r = await self._get_redis()
        ts = at if at is not None else time.time()
        key = f"{EPOCH_KEY_PREFIX}:{project_id}"
        await r.set(key, repr(ts))
        logger.info(
            "Project epoch bumped: %s (epoch=%.0f) — all session tokens issued before this are now revoked",
            project_id,
            ts,
        )
        return ts

    async def get_project_epoch(self, project_id: str) -> float | None:
        """Get a project's current revoke-all epoch watermark, if any.

        Args:
            project_id: Project identifier.

        Returns:
            The epoch timestamp, or ``None`` if no revoke-all has occurred.
        """
        r = await self._get_redis()
        key = f"{EPOCH_KEY_PREFIX}:{project_id}"
        raw = await redis_get_text(RedisWireClient(r), key)
        if raw is None:
            return None
        try:
            epoch = float(raw)
        except (TypeError, ValueError) as exc:
            raise ShieldValidationError("invalid project revocation epoch") from exc
        if not math.isfinite(epoch):
            raise ShieldValidationError("invalid project revocation epoch")
        return epoch

    async def get_reason(self, revocation_id: str) -> str | None:
        """Get revocation reason (for audit).

        Args:
            revocation_id: Identifier of the revoked token entry.

        Returns:
            Stored reason text, or None if the key is absent or expired.
        """
        r = await self._get_redis()
        key = f"{self._key_prefix}:{revocation_id}"
        return await redis_get_text(RedisWireClient(r), key)

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.aclose()
            self._redis = None


__all__ = ["RevocationStore", "REVOCATION_KEY_PREFIX", "EPOCH_KEY_PREFIX"]
