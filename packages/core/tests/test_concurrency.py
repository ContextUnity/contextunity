"""Fair async bulkhead: tenant fairness, queue reservation, deadline, cleanup."""

from __future__ import annotations

import asyncio
import time

import pytest
from contextunity.core.concurrency import (
    BulkheadDeadlineExceededError,
    BulkheadLease,
    BulkheadQueueFullError,
    FairAsyncBulkhead,
)

_DEADLINE_S = 1.0


def _bulkhead(
    *,
    global_limit: int,
    per_tenant_limit: int,
    max_queue: int,
    per_tenant_queue_limit: int,
) -> FairAsyncBulkhead:
    return FairAsyncBulkhead(
        enabled=True,
        global_limit=global_limit,
        per_tenant_limit=per_tenant_limit,
        max_queue=max_queue,
        per_tenant_queue_limit=per_tenant_queue_limit,
    )


def _deadline(seconds: float = _DEADLINE_S) -> float:
    return time.monotonic() + seconds


async def _cancel_pending(*tasks: asyncio.Task[object]) -> None:
    for task in tasks:
        if not task.done():
            task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_round_robin_serves_other_tenant_before_same_tenant_reentry() -> None:
    bulkhead = _bulkhead(
        global_limit=1,
        per_tenant_limit=1,
        max_queue=8,
        per_tenant_queue_limit=4,
    )
    order: list[str] = []
    first_entered = asyncio.Event()
    release_first = asyncio.Event()

    async def run(tenant: str, hold: bool = False) -> None:
        async with bulkhead.acquire(tenant, deadline_at=_deadline()):
            order.append(tenant)
            if hold:
                first_entered.set()
                await release_first.wait()

    first = asyncio.create_task(run("a", True))
    await asyncio.wait_for(first_entered.wait(), timeout=_DEADLINE_S)
    same_tenant = asyncio.create_task(run("a"))
    other_tenant = asyncio.create_task(run("b"))
    await asyncio.sleep(0)
    release_first.set()
    try:
        await asyncio.wait_for(
            asyncio.gather(first, same_tenant, other_tenant),
            timeout=_DEADLINE_S,
        )
    except TimeoutError:
        await _cancel_pending(first, same_tenant, other_tenant)
        raise
    assert order == ["a", "b", "a"]


@pytest.mark.asyncio
async def test_cancelled_last_waiter_cannot_duplicate_round_robin_turn() -> None:
    bulkhead = _bulkhead(
        global_limit=2,
        per_tenant_limit=2,
        max_queue=8,
        per_tenant_queue_limit=4,
    )
    holders_entered = asyncio.Event()
    release_holders = asyncio.Event()
    release_workers = asyncio.Event()
    holder_count = 0
    order: list[str] = []
    two_workers_entered = asyncio.Event()

    async def hold_capacity() -> None:
        nonlocal holder_count
        async with bulkhead.acquire("holder", deadline_at=_deadline()):
            holder_count += 1
            if holder_count == 2:
                holders_entered.set()
            await release_holders.wait()

    async def run_worker(tenant_id: str) -> None:
        async with bulkhead.acquire(tenant_id, deadline_at=_deadline()):
            order.append(tenant_id)
            if len(order) == 2:
                two_workers_entered.set()
            await release_workers.wait()

    holders = [asyncio.create_task(hold_capacity()) for _ in range(2)]
    await asyncio.wait_for(holders_entered.wait(), timeout=_DEADLINE_S)

    cancelled = asyncio.create_task(
        bulkhead.acquire("a", deadline_at=_deadline()).__aenter__(),
    )
    await asyncio.sleep(0)
    cancelled.cancel()
    await asyncio.gather(cancelled, return_exceptions=True)

    workers = [
        asyncio.create_task(run_worker("a")),
        asyncio.create_task(run_worker("a")),
        asyncio.create_task(run_worker("b")),
    ]
    await asyncio.sleep(0)
    release_holders.set()
    try:
        await asyncio.wait_for(two_workers_entered.wait(), timeout=_DEADLINE_S)
        release_workers.set()
        await asyncio.wait_for(asyncio.gather(*holders, *workers), timeout=_DEADLINE_S)
    except TimeoutError:
        release_workers.set()
        await _cancel_pending(*holders, *workers)
        raise

    assert order[:2] == ["a", "b"]


@pytest.mark.asyncio
async def test_per_tenant_queue_reserves_capacity_for_other_tenant() -> None:
    bulkhead = _bulkhead(
        global_limit=1,
        per_tenant_limit=1,
        max_queue=4,
        per_tenant_queue_limit=1,
    )
    release = asyncio.Event()

    async def hold() -> None:
        async with bulkhead.acquire("a", deadline_at=_deadline()):
            await release.wait()

    owner = asyncio.create_task(hold())
    await asyncio.sleep(0)
    queued_cm = bulkhead.acquire("a", deadline_at=_deadline())
    queued = asyncio.create_task(queued_cm.__aenter__())
    await asyncio.sleep(0)
    with pytest.raises(BulkheadQueueFullError) as captured:
        async with bulkhead.acquire("a", deadline_at=_deadline()):
            pass
    assert captured.value.details == {
        "waiting_global": 1,
        "waiting_global_limit": 4,
        "waiting_tenant": 1,
        "waiting_tenant_limit": 1,
    }
    other_cm = bulkhead.acquire("b", deadline_at=_deadline())
    other = asyncio.create_task(other_cm.__aenter__())
    release.set()
    await asyncio.wait_for(owner, timeout=_DEADLINE_S)
    lease_b: BulkheadLease = await asyncio.wait_for(other, timeout=_DEADLINE_S)
    assert lease_b.queue_wait_ms >= 0
    await _cancel_pending(queued)
    await other_cm.__aexit__(None, None, None)


@pytest.mark.asyncio
async def test_deadline_and_cancellation_do_not_leak_slots() -> None:
    bulkhead = _bulkhead(
        global_limit=1,
        per_tenant_limit=1,
        max_queue=4,
        per_tenant_queue_limit=2,
    )
    async with bulkhead.acquire("a", deadline_at=_deadline()):
        with pytest.raises(BulkheadDeadlineExceededError):
            async with bulkhead.acquire("b", deadline_at=_deadline(0.01)):
                pass
        waiter_cm = bulkhead.acquire("b", deadline_at=_deadline())
        waiter = asyncio.create_task(waiter_cm.__aenter__())
        await asyncio.sleep(0)
        await _cancel_pending(waiter)
    async with bulkhead.acquire("b", deadline_at=_deadline(0.2)):
        assert bulkhead.active_global == 1


@pytest.mark.asyncio
async def test_zero_length_queue_allows_only_immediately_runnable_work() -> None:
    bulkhead = _bulkhead(
        global_limit=1,
        per_tenant_limit=1,
        max_queue=0,
        per_tenant_queue_limit=0,
    )

    async with bulkhead.acquire("a", deadline_at=_deadline()):
        assert bulkhead.active_global == 1
        with pytest.raises(BulkheadQueueFullError):
            async with bulkhead.acquire("b", deadline_at=_deadline()):
                pass

    async with bulkhead.acquire("b", deadline_at=_deadline()):
        assert bulkhead.active_global == 1
