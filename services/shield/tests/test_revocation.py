"""Tests for RevocationStore using fakeredis FakeAsyncRedis."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Never

import pytest
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.revocation import EPOCH_KEY_PREFIX, REVOCATION_KEY_PREFIX, RevocationStore
from fakeredis import FakeAsyncRedis


@pytest.fixture
def redis_backend() -> FakeAsyncRedis:
    return FakeAsyncRedis(decode_responses=True)


class ClosingRedis:
    def __init__(self) -> None:
        self.aclose_calls = 0

    async def set(self, _key: str, _value: str, *, ex: int) -> bool:
        return ex > 0

    async def aclose(self) -> None:
        self.aclose_calls += 1


@pytest.fixture
def store(redis_backend: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch) -> RevocationStore:
    def _from_url(*_args: object, **_kwargs: object) -> FakeAsyncRedis:
        return redis_backend

    monkeypatch.setattr("redis.asyncio.from_url", _from_url)
    return RevocationStore()


@pytest.fixture
def disconnected_store(monkeypatch: pytest.MonkeyPatch) -> RevocationStore:
    def _from_url(*_args: object, **_kwargs: object) -> Never:
        raise AssertionError("must not connect to redis")

    monkeypatch.setattr("redis.asyncio.from_url", _from_url)
    return RevocationStore()


def _revocation_keys(*revocation_ids: str) -> Iterable[str]:
    for revocation_id in revocation_ids:
        yield f"{REVOCATION_KEY_PREFIX}:{revocation_id}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("revocation_id", "ttl", "reason", "expected_reason"),
    [
        pytest.param("rev-123", 900, "user logout", "user logout", id="explicit-reason-and-ttl"),
        pytest.param("rev-default", 3600, "", "revoked", id="default-blank-reason"),
    ],
)
async def test_revoke_marks_token_revoked_and_stores_reason(
    store: RevocationStore,
    redis_backend: FakeAsyncRedis,
    revocation_id: str,
    ttl: int,
    reason: str,
    expected_reason: str,
) -> None:
    await store.revoke(revocation_id, ttl=ttl, reason=reason)

    key = f"{REVOCATION_KEY_PREFIX}:{revocation_id}"
    assert await store.is_revoked(revocation_id) is True
    assert await store.get_reason(revocation_id) == expected_reason
    assert await redis_backend.get(key) == expected_reason
    assert 0 < int(await redis_backend.ttl(key)) <= ttl


@pytest.mark.asyncio
async def test_is_revoked_returns_false_for_missing_id(store: RevocationStore) -> None:
    assert await store.is_revoked("not-revoked") is False


@pytest.mark.asyncio
async def test_empty_revocation_id_does_not_open_redis_connection(
    disconnected_store: RevocationStore,
) -> None:
    assert await disconnected_store.is_revoked("") is False


@pytest.mark.asyncio
async def test_get_reason_returns_none_for_unknown_id(store: RevocationStore) -> None:
    assert await store.get_reason("unknown") is None


@pytest.mark.asyncio
async def test_revoke_batch_marks_all_tokens_with_shared_ttl_and_reason(
    store: RevocationStore,
    redis_backend: FakeAsyncRedis,
) -> None:
    revoked = await store.revoke_batch(["rev-a", "rev-b", "rev-c"], ttl=120, reason="admin")

    assert revoked == 3
    for revocation_id, key in zip(
        ("rev-a", "rev-b", "rev-c"), _revocation_keys("rev-a", "rev-b", "rev-c"), strict=True
    ):
        assert await store.is_revoked(revocation_id) is True
        assert await store.get_reason(revocation_id) == "admin"
        assert 0 < int(await redis_backend.ttl(key)) <= 120


@pytest.mark.asyncio
async def test_revoke_batch_empty_list_does_not_open_redis_connection(
    disconnected_store: RevocationStore,
) -> None:
    assert await disconnected_store.revoke_batch([]) == 0


@pytest.mark.asyncio
async def test_close_closes_redis_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_backend = ClosingRedis()

    def _from_url(*_args: object, **_kwargs: object) -> ClosingRedis:
        return redis_backend

    monkeypatch.setattr("redis.asyncio.from_url", _from_url)
    store = RevocationStore()
    await store.revoke("rev-close")
    await store.close()

    assert redis_backend.aclose_calls == 1


@pytest.mark.asyncio
async def test_bump_project_epoch_sets_watermark(
    store: RevocationStore,
    redis_backend: FakeAsyncRedis,
) -> None:
    ts = await store.bump_project_epoch("proj-a", at=1_700_000_000.0)

    assert ts == 1_700_000_000.0
    key = f"{EPOCH_KEY_PREFIX}:proj-a"
    assert await redis_backend.get(key) == repr(1_700_000_000.0)
    assert int(await redis_backend.ttl(key)) == -1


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
@pytest.mark.parametrize("epoch", ["malformed", "NaN", "inf", "-inf"])
async def test_get_project_epoch_rejects_unknown_epoch_state(
    store: RevocationStore, redis_backend: FakeAsyncRedis, epoch: str
) -> None:
    await redis_backend.set(f"{EPOCH_KEY_PREFIX}:invalid-epoch", epoch)

    with pytest.raises(ShieldValidationError, match="invalid project revocation epoch"):
        await store.get_project_epoch("invalid-epoch")


@pytest.mark.asyncio
async def test_bump_project_epoch_defaults_to_now(store: RevocationStore) -> None:
    import time

    before = time.time()
    ts = await store.bump_project_epoch("proj-c")
    after = time.time()

    assert before <= ts <= after
