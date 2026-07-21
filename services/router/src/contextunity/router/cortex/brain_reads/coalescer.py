"""Exact in-flight Brain-read coalescing with closed result types."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from contextunity.core.exceptions import SecurityError

from .bulkhead import remaining_seconds
from .contracts import (
    BrainReadCoalescerFullError,
    BrainReadDeadlineExceededError,
    BrainReadRequest,
    BrainReadResult,
    request_identity,
)


@dataclass(slots=True)
class _Inflight:
    task: asyncio.Task[BrainReadResult]
    tenant_id: str
    identity: str
    waiters: int


class ExactBrainReadCoalescer:
    """Share only an identical in-flight read; never cache completed data."""

    def __init__(
        self,
        *,
        enabled: bool,
        max_inflight: int,
        per_tenant_max_inflight: int,
    ) -> None:
        if max_inflight < 1 or per_tenant_max_inflight < 1:
            raise ValueError("Brain-read coalescer inflight limits must be positive")
        if per_tenant_max_inflight > max_inflight:
            raise ValueError("Brain-read per-tenant inflight limit cannot exceed global limit")
        self.enabled = enabled
        self.max_inflight = max_inflight
        self.per_tenant_max_inflight = per_tenant_max_inflight
        self._inflight: dict[str, _Inflight] = {}
        self._tenant_inflight: dict[str, int] = {}
        self._lock = asyncio.Lock()

    def _remove_entry_locked(self, key: str, entry: _Inflight) -> None:
        current = self._inflight.get(key)
        if current is not entry:
            return
        self._inflight.pop(key)
        remaining = self._tenant_inflight.get(entry.tenant_id, 0) - 1
        if remaining > 0:
            self._tenant_inflight[entry.tenant_id] = remaining
        else:
            self._tenant_inflight.pop(entry.tenant_id, None)

    async def _release_waiter(self, key: str, entry: _Inflight) -> None:
        cancelled_owner: asyncio.Task[BrainReadResult] | None = None
        async with self._lock:
            current = self._inflight.get(key)
            if current is not entry:
                return
            entry.waiters -= 1
            if entry.waiters == 0 and not entry.task.done():
                entry.task.cancel()
                cancelled_owner = entry.task
            if entry.task.done() or entry.waiters == 0:
                self._remove_entry_locked(key, entry)
        if cancelled_owner is not None:
            await asyncio.gather(cancelled_owner, return_exceptions=True)

    async def run(
        self,
        request: BrainReadRequest,
        *,
        create_owner: Callable[[], Awaitable[BrainReadResult]],
        deadline_at: float,
    ) -> tuple[BrainReadResult, bool]:
        """Run or join an exact request."""
        if not self.enabled:
            return await create_owner(), False
        key = request_identity(request)
        async with self._lock:
            entry = self._inflight.get(key)
            if entry is not None and entry.task.done():
                self._remove_entry_locked(key, entry)
                entry = None
            if entry is not None:
                if entry.tenant_id != request.authority.tenant_id or entry.identity != key:
                    raise SecurityError("cross-authority Brain-read coalescing rejected")
                entry.waiters += 1
                coalesced = True
            else:
                tenant_inflight = self._tenant_inflight.get(request.authority.tenant_id, 0)
                if len(self._inflight) >= self.max_inflight:
                    raise BrainReadCoalescerFullError(
                        message="Brain-read coalescer global inflight capacity exhausted"
                    )
                if tenant_inflight >= self.per_tenant_max_inflight:
                    raise BrainReadCoalescerFullError(
                        message="Brain-read coalescer tenant inflight capacity exhausted"
                    )

                async def _run_owner() -> BrainReadResult:
                    return await create_owner()

                task = asyncio.create_task(_run_owner())
                entry = _Inflight(
                    task=task,
                    tenant_id=request.authority.tenant_id,
                    identity=key,
                    waiters=1,
                )
                self._inflight[key] = entry
                self._tenant_inflight[entry.tenant_id] = tenant_inflight + 1
                coalesced = False
        try:
            try:
                async with asyncio.timeout(remaining_seconds(deadline_at)):
                    result = await asyncio.shield(entry.task)
            except TimeoutError as exc:
                raise BrainReadDeadlineExceededError(
                    message="Brain-read deadline exceeded while awaiting exact request"
                ) from exc
            return result, coalesced
        finally:
            await asyncio.shield(self._release_waiter(key, entry))


__all__ = ["ExactBrainReadCoalescer"]
