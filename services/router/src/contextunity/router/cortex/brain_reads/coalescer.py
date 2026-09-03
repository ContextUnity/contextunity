"""Exact in-flight Brain-read coalescing with closed result types."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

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


class _FinalWaiterCleanupBarrier(Protocol):
    """Test-only lifecycle synchronization before final waiter cleanup."""

    async def pause(self) -> None:
        """Wait until the test releases final waiter cleanup."""


@dataclass(frozen=True, slots=True)
class WaiterCleanupState:
    """State observed while releasing one exact-read waiter."""

    waiters: int
    owner_completed: bool


@dataclass(frozen=True, slots=True)
class WaiterCleanupTransition:
    """Side effects required after releasing one exact-read waiter."""

    remaining_waiters: int
    cancel_owner: bool
    remove_entry: bool


def waiter_cleanup_transition(state: WaiterCleanupState) -> WaiterCleanupTransition:
    """Release one waiter without retaining a completed owner for a later read."""
    if state.waiters < 1:
        raise ValueError("Brain-read coalescer waiter count must be positive")
    remaining_waiters = state.waiters - 1
    return WaiterCleanupTransition(
        remaining_waiters=remaining_waiters,
        cancel_owner=remaining_waiters == 0 and not state.owner_completed,
        remove_entry=state.owner_completed or remaining_waiters == 0,
    )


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
        self._final_waiter_cleanup_barrier: _FinalWaiterCleanupBarrier | None = None

    @classmethod
    def from_test_factory(
        cls,
        *,
        enabled: bool,
        max_inflight: int,
        per_tenant_max_inflight: int,
        final_waiter_cleanup_barrier: _FinalWaiterCleanupBarrier,
    ) -> ExactBrainReadCoalescer:
        """Create a coalescer with an internal test-only lifecycle barrier."""
        coalescer = cls(
            enabled=enabled,
            max_inflight=max_inflight,
            per_tenant_max_inflight=per_tenant_max_inflight,
        )
        coalescer._final_waiter_cleanup_barrier = final_waiter_cleanup_barrier
        return coalescer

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

    async def _pause_final_waiter_cleanup(self, key: str, entry: _Inflight) -> None:
        barrier = self._final_waiter_cleanup_barrier
        if barrier is None:
            return
        async with self._lock:
            is_current_entry = self._inflight.get(key) is entry
            is_final_cleanup = is_current_entry and entry.waiters == 1 and entry.task.done()
        if is_final_cleanup:
            await barrier.pause()

    async def _release_waiter(self, key: str, entry: _Inflight) -> None:
        cancelled_owner: asyncio.Task[BrainReadResult] | None = None
        await self._pause_final_waiter_cleanup(key, entry)
        async with self._lock:
            current = self._inflight.get(key)
            if current is not entry:
                return
            transition = waiter_cleanup_transition(
                WaiterCleanupState(
                    waiters=entry.waiters,
                    owner_completed=entry.task.done(),
                )
            )
            entry.waiters = transition.remaining_waiters
            if transition.cancel_owner:
                entry.task.cancel()
                cancelled_owner = entry.task
            if transition.remove_entry:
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


__all__ = [
    "ExactBrainReadCoalescer",
    "WaiterCleanupState",
    "WaiterCleanupTransition",
    "waiter_cleanup_transition",
]
