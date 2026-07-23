"""Composition root for resolved Brain reads."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from contextunity.core.search_cells import SearchCellsResult

from .bulkhead import BrainReadBulkhead, remaining_seconds
from .coalescer import ExactBrainReadCoalescer
from .contracts import (
    BrainReadDeadlineExceededError,
    BrainReadExecutionOutcome,
    BrainReadRequest,
    BrainReadResult,
    CellSearchRead,
    request_identity,
    with_effective_depth,
)
from .policy import BrainReadPressureSource, RetrievalDegradationPolicy
from .run_cache import get_active_brain_read_run_cache


@dataclass(frozen=True, slots=True)
class BrainReadExecution:
    request: BrainReadRequest
    outcome: BrainReadExecutionOutcome
    degraded: bool
    queue_wait_ms: float
    duration_ms: float
    controlled: bool


class BrainReadControlPlane:
    """Resolve policy, exact ownership, fair bulkhead acquisition and one deadline."""

    def __init__(
        self,
        *,
        bulkhead: BrainReadBulkhead,
        coalescer: ExactBrainReadCoalescer,
        policy: RetrievalDegradationPolicy,
        deadline_ms: int,
        pressure_source: BrainReadPressureSource | None = None,
    ) -> None:
        if deadline_ms < 1:
            raise ValueError("Brain-read deadline_ms must be positive")
        self.bulkhead = bulkhead
        self.coalescer = coalescer
        self.policy = policy
        self._pressure_source = pressure_source or bulkhead
        self.deadline_ms = deadline_ms

    @classmethod
    def from_config(cls) -> BrainReadControlPlane:
        from contextunity.router.core.config.main import get_core_config

        config = get_core_config().memory.brain_reads
        return cls(
            bulkhead=BrainReadBulkhead(
                enabled=config.bulkhead.enabled,
                global_limit=config.bulkhead.global_limit,
                per_tenant_limit=config.bulkhead.per_tenant_limit,
                max_queue=config.bulkhead.max_queue,
                per_tenant_queue_limit=config.bulkhead.per_tenant_queue_limit,
            ),
            coalescer=ExactBrainReadCoalescer(
                enabled=config.coalescing.enabled,
                max_inflight=config.coalescing.max_inflight,
                per_tenant_max_inflight=config.coalescing.per_tenant_max_inflight,
            ),
            policy=RetrievalDegradationPolicy(
                enabled=config.degradation.enabled,
                pressure_threshold=config.degradation.pressure_threshold,
                high_pressure_threshold=config.degradation.high_pressure_threshold,
                max_steps=config.degradation.max_steps,
            ),
            deadline_ms=config.bulkhead.deadline_ms,
        )

    async def execute(
        self,
        request: BrainReadRequest,
        operation: Callable[[BrainReadRequest], Awaitable[BrainReadResult]],
    ) -> tuple[BrainReadResult, BrainReadExecution]:
        started = time.monotonic()
        deadline_at = started + self.deadline_ms / 1000.0
        pressure = self._pressure_source.snapshot(request.authority.tenant_id)
        concrete, degraded = self.policy.resolve(request, pressure)
        from contextunity.router.cortex.router_censor_runtime import (
            get_active_censor_memory_depth,
        )

        censor_depth = get_active_censor_memory_depth()
        if censor_depth == "shallow" and concrete.effective_depth != "shallow":
            concrete = with_effective_depth(concrete, "shallow")
            degraded = True
        run_cache = get_active_brain_read_run_cache()
        cache_key = request_identity(concrete) if isinstance(concrete, CellSearchRead) else None
        if run_cache is not None and cache_key is not None:
            cached = run_cache.get(cache_key)
            if cached is not None:
                return cached, BrainReadExecution(
                    request=concrete,
                    outcome="cache_hit",
                    degraded=degraded,
                    queue_wait_ms=0.0,
                    duration_ms=max(0.0, (time.monotonic() - started) * 1000.0),
                    controlled=True,
                )
        queue_wait_ms = 0.0

        async def _owner() -> BrainReadResult:
            nonlocal queue_wait_ms
            async with self.bulkhead.acquire(
                concrete.authority.tenant_id,
                deadline_at=deadline_at,
            ) as wait_ms:
                queue_wait_ms = wait_ms
                try:
                    async with asyncio.timeout(remaining_seconds(deadline_at)):
                        return await operation(concrete)
                except TimeoutError as exc:
                    raise BrainReadDeadlineExceededError(
                        message="Brain-read deadline exceeded during Brain SDK call"
                    ) from exc

        result, coalesced = await self.coalescer.run(
            concrete,
            create_owner=_owner,
            deadline_at=deadline_at,
        )
        if (
            run_cache is not None
            and cache_key is not None
            and isinstance(result, SearchCellsResult)
        ):
            run_cache.put(cache_key, result)
        outcome: BrainReadExecutionOutcome = "coalesced" if coalesced else "executed"
        controlled = self.bulkhead.enabled or self.coalescer.enabled or self.policy.enabled
        return result, BrainReadExecution(
            request=concrete,
            outcome=outcome,
            degraded=degraded,
            queue_wait_ms=queue_wait_ms,
            duration_ms=max(0.0, (time.monotonic() - started) * 1000.0),
            controlled=controlled,
        )


_control_plane: BrainReadControlPlane | None = None


def get_brain_read_control_plane() -> BrainReadControlPlane:
    global _control_plane
    if _control_plane is None:
        _control_plane = BrainReadControlPlane.from_config()
    return _control_plane


def reset_brain_read_control_plane() -> None:
    global _control_plane
    _control_plane = None


__all__ = [
    "BrainReadControlPlane",
    "BrainReadExecution",
    "get_brain_read_control_plane",
    "reset_brain_read_control_plane",
]
