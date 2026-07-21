"""Runtime parity checks for auto-extract coordination."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from uuid import NAMESPACE_URL, uuid5

import pytest
from contextunity.core.sdk.conversation import (
    ConversationRecordRef,
    conversation_source_hash,
)
from contextunity.core.tokens import TokenBuilder

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.exceptions import RouterStorageError
from contextunity.router.cortex.memory.auto_extract_coordination import (
    CoordinationDecision,
    InMemoryExtractionCoordinator,
    RedisExtractionCoordinator,
)


def _conversation_ref(identity: str, *, tenant_id: str = "acme_backend") -> ConversationRecordRef:
    return ConversationRecordRef(
        record_id=uuid5(NAMESPACE_URL, f"test:conversation:{tenant_id}:{identity}"),
        tenant_id=tenant_id,
        source_hash=conversation_source_hash(f"test:{tenant_id}:{identity}"),
        idempotency_key=f"test:{identity}",
    )


class _AtomicStore:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def set_if_absent(self, key: str, value: str, *, ttl_seconds: int) -> bool:
        del ttl_seconds
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def get_required(self, key: str) -> str | None:
        return self.values.get(key)

    async def compare_and_delete(self, key: str, expected: str) -> bool:
        if self.values.get(key) != expected:
            return False
        del self.values[key]
        return True

    async def compare_and_set(
        self,
        key: str,
        expected: str,
        value: str,
        *,
        ttl_seconds: int | None,
    ) -> bool:
        del ttl_seconds
        if self.values.get(key) != expected:
            return False
        self.values[key] = value
        return True


async def _acquire(
    coordinator: InMemoryExtractionCoordinator | RedisExtractionCoordinator,
) -> CoordinationDecision:
    return await coordinator.acquire(
        trigger="graph_completion",
        tenant_id="tenant-a",
        user_id="user-a",
        conversation_hash="sha256:conversation",
        hash_dedup=True,
        cooldown_seconds=0,
        lease_seconds=300,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["memory", "redis"])
async def test_successful_exact_conversation_is_deduplicated(kind: str) -> None:
    coordinator = (
        InMemoryExtractionCoordinator()
        if kind == "memory"
        else RedisExtractionCoordinator(_AtomicStore())
    )
    first = await _acquire(coordinator)
    assert first.lease is not None
    assert await coordinator.complete(first.lease, success=True) is True

    repeated = await _acquire(coordinator)
    assert repeated.lease is None
    assert repeated.reason == "hash_dedup"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["memory", "redis"])
async def test_failed_attempt_releases_lease(kind: str) -> None:
    coordinator = (
        InMemoryExtractionCoordinator()
        if kind == "memory"
        else RedisExtractionCoordinator(_AtomicStore())
    )
    first = await _acquire(coordinator)
    assert first.lease is not None
    assert await coordinator.complete(first.lease, success=False) is True
    assert (await _acquire(coordinator)).lease is not None


@pytest.mark.asyncio
async def test_concurrent_attempt_reports_in_progress() -> None:
    coordinator = InMemoryExtractionCoordinator()
    assert (await _acquire(coordinator)).lease is not None
    repeated = await _acquire(coordinator)
    assert repeated.reason == "extraction_in_progress"


@pytest.mark.asyncio
async def test_lease_token_cannot_finalize_new_owner() -> None:
    store = _AtomicStore()
    coordinator = RedisExtractionCoordinator(store)
    first = await _acquire(coordinator)
    assert first.lease is not None
    store.values[first.lease.key] = "new-owner"
    assert await coordinator.complete(first.lease, success=True) is False
    assert store.values[first.lease.key] == "new-owner"


@pytest.mark.asyncio
async def test_deployed_coordination_failure_skips_before_extraction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextunity.router.cortex.memory.auto_extract as runtime

    config = RouterConfig()
    config.local_mode = False
    config.memory.auto_extract.enabled = True
    config.memory.auto_extract.min_messages = 1
    set_core_config(config)
    runtime.reset_auto_extract_coordinator()
    token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-a",
        permissions=["brain:write"],
        ttl_s=300,
        allowed_tenants=["tenant-a"],
    )
    faults: list[dict[str, object]] = []

    def _unavailable() -> None:
        raise RouterStorageError("redis unavailable")

    async def _capture_fault(exc: BaseException | None, **kwargs: object) -> None:
        del exc
        faults.append(dict(kwargs))

    async def _must_not_run(*args: object, **kwargs: object) -> dict[str, object]:
        del args, kwargs
        raise AssertionError("provider path must not run without coordination")

    def _schedule(coro: Coroutine[object, object, object]) -> None:
        asyncio.get_running_loop().create_task(coro)

    monkeypatch.setattr(runtime, "get_auto_extract_coordinator", _unavailable)
    monkeypatch.setattr(runtime, "_write_auto_extract_dlq", _capture_fault)
    monkeypatch.setattr(runtime, "run_auto_extract", _must_not_run)
    monkeypatch.setattr(runtime, "_schedule_background", _schedule)
    try:
        runtime.maybe_schedule_auto_extract(
            state={
                "__token__": token,
                "messages": [{"role": "user", "content": "stable preference"}],
            },
            conversation_record_ref=_conversation_ref(
                "conversation_record-a", tenant_id="tenant-a"
            ),
        )
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    finally:
        reset_core_config()
        runtime.reset_auto_extract_coordinator()

    assert faults
    assert faults[0]["error_code"] == "extract.coordination_unavailable"
