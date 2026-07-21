"""Router Brain-read bulkhead over the shared fair scheduler."""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core.concurrency import (
    BulkheadDeadlineExceededError,
    BulkheadQueueFullError,
    FairAsyncBulkhead,
)

from .contracts import BrainReadDeadlineExceededError, BrainReadQueueFullError
from .policy import BrainReadPressure


class BrainReadBulkhead:
    def __init__(
        self,
        *,
        enabled: bool,
        global_limit: int,
        per_tenant_limit: int,
        max_queue: int,
        per_tenant_queue_limit: int,
    ) -> None:
        self._scheduler = FairAsyncBulkhead(
            enabled=enabled,
            global_limit=global_limit,
            per_tenant_limit=per_tenant_limit,
            max_queue=max_queue,
            per_tenant_queue_limit=per_tenant_queue_limit,
        )

    @property
    def enabled(self) -> bool:
        return self._scheduler.enabled

    def snapshot(self, tenant_id: str) -> BrainReadPressure:
        return BrainReadPressure(
            active_global=self._scheduler.active_global,
            active_tenant=self._scheduler.active_for_tenant(tenant_id),
            waiting_global=self._scheduler.waiting_global,
            waiting_tenant=self._scheduler.waiting_for_tenant(tenant_id),
            global_limit=self._scheduler.global_limit,
            tenant_limit=self._scheduler.per_tenant_limit,
            queue_limit=self._scheduler.max_queue,
            tenant_queue_limit=self._scheduler.per_tenant_queue_limit,
        )

    @asynccontextmanager
    async def acquire(
        self,
        tenant_id: str,
        *,
        deadline_at: float,
    ) -> AsyncGenerator[float, None]:
        try:
            async with self._scheduler.acquire(tenant_id, deadline_at=deadline_at) as lease:
                yield lease.queue_wait_ms
        except BulkheadQueueFullError as exc:
            raise BrainReadQueueFullError(message=exc.message) from exc
        except BulkheadDeadlineExceededError as exc:
            raise BrainReadDeadlineExceededError(message=exc.message) from exc


def remaining_seconds(deadline_at: float) -> float:
    remaining = deadline_at - time.monotonic()
    if remaining <= 0:
        raise BrainReadDeadlineExceededError(message="Brain-read deadline exceeded")
    return remaining


__all__ = ["BrainReadBulkhead", "remaining_seconds"]
