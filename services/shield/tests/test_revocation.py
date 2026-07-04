"""Tests for RevocationStore using an in-memory Redis double."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

import pytest
from contextunity.shield.revocation import EPOCH_KEY_PREFIX, REVOCATION_KEY_PREFIX, RevocationStore
from redis.asyncio import Redis


class _InMemoryPipeline:
    """Small redis.asyncio pipeline double for batch revocation."""

    def __init__(self, redis: _InMemoryRedis) -> None:
        self._redis = redis
        self._pending: list[tuple[str, str, int | None]] = []

    def set(self, key: str, value: str, *, ex: int | None = None) -> "_InMemoryPipeline":
        self._pending.append((key, value, ex))
        return self

    async def execute(self) -> list[bool]:
        for key, value, ex in self._pending:
            await self._redis.set(key, value, ex=ex)
        results = [True] * len(self._pending)
        self._pending.clear()
        return results


class _InMemoryRedis:
    """Minimal async Redis double for RevocationStore tests."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.expirations: dict[str, int | None] = {}
        self.closed = False
        self.set_calls: list[tuple[str, str, int | None]] = []

    async def set(self, key: str, value: str, *, ex: int | None = None) -> bool:
        self.data[key] = value
        self.expirations[key] = ex
        self.set_calls.append((key, value, ex))
        return True

    async def exists(self, key: str) -> int:
        return int(key in self.data)

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    def pipeline(self) -> _InMemoryPipeline:
        return _InMemoryPipeline(self)

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture
def redis_backend() -> _InMemoryRedis:
    return _InMemoryRedis()


@pytest.fixture
def store(redis_backend: _InMemoryRedis) -> RevocationStore:
    revocation_store = RevocationStore()
    revocation_store._redis = cast(Redis, redis_backend)
    return revocation_store


def _revocation_keys(*revocation_ids: str) -> Iterable[str]:
    for revocation_id in revocation_ids:
        yield f"{REVOCATION_KEY_PREFIX}:{revocation_id}"


@pytest.mark.asyncio
async def test_revoke_marks_token_revoked_and_stores_reason(
    store: RevocationStore,
    redis_backend: _InMemoryRedis,
) -> None:
    await store.revoke("rev-123", ttl=900, reason="user logout")

    key = f"{REVOCATION_KEY_PREFIX}:rev-123"
    assert await store.is_revoked("rev-123") is True
    assert await store.get_reason("rev-123") == "user logout"
    assert redis_backend.expirations[key] == 900
    assert redis_backend.set_calls == [(key, "user logout", 900)]


@pytest.mark.asyncio
async def test_revoke_uses_default_reason(store: RevocationStore) -> None:
    await store.revoke("rev-default")

    assert await store.is_revoked("rev-default") is True
    assert await store.get_reason("rev-default") == "revoked"


@pytest.mark.asyncio
async def test_is_revoked_returns_false_for_missing_and_empty_ids(
    store: RevocationStore,
) -> None:
    assert await store.is_revoked("not-revoked") is False
    assert await store.is_revoked("") is False


@pytest.mark.asyncio
async def test_empty_revocation_id_does_not_open_redis_connection() -> None:
    store = RevocationStore()

    assert await store.is_revoked("") is False
    assert store._redis is None


@pytest.mark.asyncio
async def test_get_reason_returns_none_for_unknown_id(store: RevocationStore) -> None:
    assert await store.get_reason("unknown") is None


@pytest.mark.asyncio
async def test_revoke_batch_marks_all_tokens_with_shared_ttl_and_reason(
    store: RevocationStore,
    redis_backend: _InMemoryRedis,
) -> None:
    revoked = await store.revoke_batch(["rev-a", "rev-b", "rev-c"], ttl=120, reason="admin")

    assert revoked == 3
    for revocation_id, key in zip(
        ("rev-a", "rev-b", "rev-c"), _revocation_keys("rev-a", "rev-b", "rev-c"), strict=True
    ):
        assert await store.is_revoked(revocation_id) is True
        assert await store.get_reason(revocation_id) == "admin"
        assert redis_backend.expirations[key] == 120


@pytest.mark.asyncio
async def test_revoke_batch_empty_list_does_not_open_redis_connection() -> None:
    store = RevocationStore()

    assert await store.revoke_batch([]) == 0
    assert store._redis is None


@pytest.mark.asyncio
async def test_close_closes_redis_connection(
    store: RevocationStore,
    redis_backend: _InMemoryRedis,
) -> None:
    await store.close()

    assert redis_backend.closed is True
    assert store._redis is None


# ── Project epoch (revoke-all) ──────────────────────────────────────


@pytest.mark.asyncio
async def test_bump_project_epoch_sets_watermark(
    store: RevocationStore,
    redis_backend: _InMemoryRedis,
) -> None:
    ts = await store.bump_project_epoch("proj-a", at=1_700_000_000.0)

    assert ts == 1_700_000_000.0
    key = f"{EPOCH_KEY_PREFIX}:proj-a"
    assert redis_backend.data[key] == repr(1_700_000_000.0)
    assert redis_backend.expirations[key] is None  # no TTL — persists


@pytest.mark.asyncio
async def test_get_project_epoch_round_trips(store: RevocationStore) -> None:
    await store.bump_project_epoch("proj-b", at=1_700_000_500.0)

    assert await store.get_project_epoch("proj-b") == 1_700_000_500.0


@pytest.mark.asyncio
async def test_get_project_epoch_returns_none_when_never_bumped(
    store: RevocationStore,
) -> None:
    assert await store.get_project_epoch("never-bumped") is None


@pytest.mark.asyncio
async def test_bump_project_epoch_defaults_to_now(store: RevocationStore) -> None:
    import time

    before = time.time()
    ts = await store.bump_project_epoch("proj-c")
    after = time.time()

    assert before <= ts <= after
