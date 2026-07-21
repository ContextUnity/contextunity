"""Pure Brain-read degradation policy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import BRAIN_READ_DEPTHS

from .contracts import BrainReadRequest, with_effective_depth

_DEPTHS = tuple(reversed(BRAIN_READ_DEPTHS))


@dataclass(frozen=True, slots=True)
class BrainReadPressure:
    active_global: int
    active_tenant: int
    waiting_global: int
    waiting_tenant: int
    global_limit: int
    tenant_limit: int
    queue_limit: int
    tenant_queue_limit: int

    def utilization(self) -> float:
        values = [
            self.active_global / self.global_limit,
            self.active_tenant / self.tenant_limit,
        ]
        if self.queue_limit > 0:
            values.append(self.waiting_global / self.queue_limit)
        if self.tenant_queue_limit > 0:
            values.append(self.waiting_tenant / self.tenant_queue_limit)
        return max(values)


class BrainReadPressureSource(Protocol):
    """Trusted runtime boundary for scheduler-owned pressure observations."""

    def snapshot(self, tenant_id: str) -> BrainReadPressure: ...


class RetrievalDegradationPolicy:
    def __init__(
        self,
        *,
        enabled: bool,
        pressure_threshold: float,
        high_pressure_threshold: float,
        max_steps: int,
    ) -> None:
        if not 0.0 < pressure_threshold <= high_pressure_threshold <= 1.0:
            raise ConfigurationError(message="invalid Brain-read degradation thresholds")
        if not 0 <= max_steps <= 3:
            raise ConfigurationError(message="Brain-read max_steps must be 0..3")
        self.enabled = enabled
        self.pressure_threshold = pressure_threshold
        self.high_pressure_threshold = high_pressure_threshold
        self.max_steps = max_steps

    def resolve(
        self,
        request: BrainReadRequest,
        pressure: BrainReadPressure,
    ) -> tuple[BrainReadRequest, bool]:
        """Resolve concrete SDK parameters; never return evidence-only degradation."""
        if not self.enabled or self.max_steps == 0:
            return request, False
        utilization = pressure.utilization()
        if utilization < self.pressure_threshold:
            return request, False
        steps = 2 if utilization >= self.high_pressure_threshold else 1
        index = _DEPTHS.index(request.requested_depth)
        target = _DEPTHS[min(len(_DEPTHS) - 1, index + min(steps, self.max_steps))]
        if target == request.requested_depth:
            return request, False
        return with_effective_depth(request, target), True


__all__ = [
    "BrainReadPressure",
    "BrainReadPressureSource",
    "RetrievalDegradationPolicy",
]
