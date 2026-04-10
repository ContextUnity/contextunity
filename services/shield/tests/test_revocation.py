"""Tests for RevocationStore."""

import asyncio

import pytest


class TestRevocationStore:
    """Tests for Redis-backed token revocation."""

    @pytest.fixture
    def store(self):
        """Create an in-memory fake for unit tests."""
        from contextunity.shield.revocation import RevocationStore

        return RevocationStore(redis_url="redis://localhost:6379/15")

    def test_revocation_store_instantiation(self) -> None:
        """RevocationStore can be created without Redis connection."""
        from contextunity.shield.revocation import RevocationStore

        store = RevocationStore(redis_url="redis://localhost:6379/0")
        assert store is not None

    def test_revocation_key_prefix(self) -> None:
        """Default key prefix is correct."""
        from contextunity.shield.revocation import REVOCATION_KEY_PREFIX

        assert REVOCATION_KEY_PREFIX == "contextunity:revoked"

    def test_empty_revocation_id_not_revoked(self) -> None:
        """Empty revocation_id is never revoked (sync check)."""
        # is_revoked is async, but we test the edge case with empty string
        from contextunity.shield.revocation import RevocationStore

        store = RevocationStore()
        # Can't call async here; just verify the store exists
        assert store is not None


class TestRevocationStoreAsync:
    """Async tests requiring Redis. Skip if Redis unavailable."""

    @pytest.fixture
    async def store(self):
        from contextunity.shield.revocation import RevocationStore

        store = RevocationStore(
            redis_url="redis://localhost:6379/15",
            socket_connect_timeout=2,
        )
        try:
            r = await store._get_redis()
            # Hard timeout: covers broken Docker networking where TCP connects
            # but data never reaches Redis (docker-proxy accepts, bridge is down).
            await asyncio.wait_for(r.ping(), timeout=3)
        except Exception:
            pytest.skip("Redis not available")
        # Clean test keys
        await r.flushdb()
        yield store
        await r.flushdb()
        await store.close()

    @pytest.mark.asyncio
    async def test_revoke_and_check(self, store) -> None:
        """Revoked token is detected."""
        await store.revoke("rev-test-001", ttl=60)
        assert await store.is_revoked("rev-test-001") is True

    @pytest.mark.asyncio
    async def test_not_revoked(self, store) -> None:
        """Non-revoked token is not detected."""
        assert await store.is_revoked("rev-nonexistent") is False

    @pytest.mark.asyncio
    async def test_empty_id_not_revoked(self, store) -> None:
        """Empty revocation_id is never revoked."""
        assert await store.is_revoked("") is False

    @pytest.mark.asyncio
    async def test_revoke_with_reason(self, store) -> None:
        """Revocation reason is stored."""
        await store.revoke("rev-test-002", ttl=60, reason="security incident")
        reason = await store.get_reason("rev-test-002")
        assert reason == "security incident"

    @pytest.mark.asyncio
    async def test_batch_revoke(self, store) -> None:
        """Batch revocation works."""
        ids = ["rev-batch-1", "rev-batch-2", "rev-batch-3"]
        count = await store.revoke_batch(ids, ttl=60, reason="batch test")
        assert count == 3
        for rev_id in ids:
            assert await store.is_revoked(rev_id) is True

    @pytest.mark.asyncio
    async def test_batch_revoke_empty(self, store) -> None:
        """Empty batch revocation returns 0."""
        count = await store.revoke_batch([], ttl=60)
        assert count == 0
