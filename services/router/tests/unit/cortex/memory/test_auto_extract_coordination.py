"""Public coordinator contract checks for auto-extract scheduling."""

from __future__ import annotations

import pytest

from contextunity.router.cortex.memory.auto_extract_contracts import AutoExtractTrigger
from contextunity.router.cortex.memory.auto_extract_coordination import (
    CoordinationDecision,
    InMemoryExtractionCoordinator,
    RedisExtractionCoordinator,
)

from .auto_extract_test_support import AtomicCoordinationStore


async def acquire_extract(
    coordinator: InMemoryExtractionCoordinator | RedisExtractionCoordinator,
    *,
    trigger: AutoExtractTrigger = "graph_completion",
    conversation_hash: str = "sha256:conversation",
) -> CoordinationDecision:
    return await coordinator.acquire(
        trigger=trigger,
        tenant_id="tenant-a",
        user_id="user-a",
        conversation_hash=conversation_hash,
        hash_dedup=True,
        cooldown_seconds=0,
        lease_seconds=300,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["memory", "redis"])
async def test_completed_conversation_dedup_is_scoped_to_its_content_hash(kind: str) -> None:
    coordinator = (
        InMemoryExtractionCoordinator()
        if kind == "memory"
        else RedisExtractionCoordinator(AtomicCoordinationStore())
    )
    first = await acquire_extract(coordinator)
    assert first.lease is not None
    assert await coordinator.complete(first.lease, success=True) is True

    repeated = await acquire_extract(coordinator)
    assert repeated.lease is None
    assert repeated.reason == "hash_dedup"
    changed = await acquire_extract(coordinator, conversation_hash="sha256:changed")
    assert changed.lease is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["memory", "redis"])
async def test_failed_attempt_releases_lease(kind: str) -> None:
    coordinator = (
        InMemoryExtractionCoordinator()
        if kind == "memory"
        else RedisExtractionCoordinator(AtomicCoordinationStore())
    )
    first = await acquire_extract(coordinator)
    assert first.lease is not None
    assert await coordinator.complete(first.lease, success=False) is True
    assert (await acquire_extract(coordinator)).lease is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["memory", "redis"])
async def test_user_turn_cooldown_rejects_changed_content(kind: str) -> None:
    coordinator = (
        InMemoryExtractionCoordinator()
        if kind == "memory"
        else RedisExtractionCoordinator(AtomicCoordinationStore())
    )
    first = await acquire_extract(
        coordinator,
        trigger="user_message",
        conversation_hash="sha256:first",
    )
    assert first.lease is not None
    assert await coordinator.complete(first.lease, success=True) is True

    repeated = await coordinator.acquire(
        trigger="user_message",
        tenant_id="tenant-a",
        user_id="user-a",
        conversation_hash="sha256:changed",
        hash_dedup=True,
        cooldown_seconds=300,
        lease_seconds=300,
    )
    assert repeated.lease is None
    assert repeated.reason == "cooldown_active"


@pytest.mark.asyncio
async def test_concurrent_attempt_reports_in_progress() -> None:
    coordinator = InMemoryExtractionCoordinator()
    assert (await acquire_extract(coordinator)).lease is not None
    repeated = await acquire_extract(coordinator)
    assert repeated.reason == "extraction_in_progress"


@pytest.mark.asyncio
async def test_lease_token_cannot_finalize_new_owner() -> None:
    store = AtomicCoordinationStore()
    coordinator = RedisExtractionCoordinator(store)
    first = await acquire_extract(coordinator)
    assert first.lease is not None
    store.values[first.lease.key] = "new-owner"
    assert await coordinator.complete(first.lease, success=True) is False
    assert store.values[first.lease.key] == "new-owner"


pytestmark = pytest.mark.ordinary
