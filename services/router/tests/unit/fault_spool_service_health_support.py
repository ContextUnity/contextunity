"""Typed fakes for Router FaultSpool service-health seam tests."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Literal

from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolBatchResult,
    FaultSpoolStatus,
)
from contextunity.core.service_health import ServiceDegradationTransition


@dataclass
class RecordingPublisher:
    """Records one synchronous degradation reconciliation boundary."""

    result: bool = True
    failure: Exception | None = None
    submissions: list[tuple[ServiceDegradationTransition, ...]] = field(default_factory=list)

    def submit_reconciliation(self, transitions: tuple[ServiceDegradationTransition, ...]) -> bool:
        self.submissions.append(transitions)
        if self.failure is not None:
            raise self.failure
        return self.result


@dataclass
class ReplaySequence:
    """Returns typed batches and stops the public loop after its final poll."""

    statuses: tuple[FaultSpoolStatus, ...]
    stop_event: asyncio.Event
    calls: int = 0

    async def replay(self) -> FaultSpoolBatchResult:
        status = self.statuses[self.calls]
        self.calls += 1
        if self.calls == len(self.statuses):
            self.stop_event.set()
        return FaultSpoolBatchResult(
            lease_acquired=True,
            claimed_count=0,
            outcomes=(),
            status=status,
        )


class PollAfterFirstEvent(asyncio.Event):
    """Makes one loop poll immediate, then retains normal stop-event semantics."""

    def __init__(self) -> None:
        super().__init__()
        self.wait_calls = 0

    async def wait(self) -> Literal[True]:
        self.wait_calls += 1
        if self.wait_calls == 1:
            return True
        return await super().wait()


@dataclass(frozen=True)
class StatusProbe:
    """Exposes the typed fallback status used after a replay outage."""

    sample: FaultSpoolStatus

    def status(self) -> FaultSpoolStatus:
        return self.sample
