"""Router-owned adapter from typed FaultSpool status to Core degradation state."""

from __future__ import annotations

from contextunity.core.sdk.clients.router.fault_spool_models import FaultSpoolStatus
from contextunity.core.service_health import ServiceDegradationCode, ServiceDegradationTransition
from contextunity.core.service_health.models import ServiceSeverity
from contextunity.core.service_health.runtime import try_get_service_degradation_publisher


def fault_spool_degradation_transitions(
    status: FaultSpoolStatus,
) -> tuple[ServiceDegradationTransition, ...]:
    """Map one typed tenant-free spool status to the four closed signals."""
    specs: tuple[tuple[ServiceDegradationCode, ServiceSeverity, bool], ...] = (
        (
            ServiceDegradationCode.ROUTER_FAULT_SPOOL_BACKLOG,
            "warning",
            status.pending_count > 0,
        ),
        (
            ServiceDegradationCode.ROUTER_FAULT_SPOOL_NEAR_LIMIT,
            "warning",
            status.capacity_state == "near_limit",
        ),
        (
            ServiceDegradationCode.ROUTER_FAULT_SPOOL_FULL,
            "critical",
            status.capacity_state == "full",
        ),
        (
            ServiceDegradationCode.ROUTER_FAULT_SPOOL_POISON_PRESENT,
            "critical",
            status.poison_count > 0,
        ),
    )
    return tuple(
        ServiceDegradationTransition(
            component="fault_spool",
            code=code,
            severity=severity,
            state="active" if active else "recovered",
        )
        for code, severity, active in specs
    )


async def publish_fault_spool_status(status: FaultSpoolStatus) -> bool:
    """Idempotently reconcile one current Router-owned status sample."""
    publisher = try_get_service_degradation_publisher("router")
    if publisher is None:
        return False
    return publisher.submit_reconciliation(fault_spool_degradation_transitions(status))


__all__ = ["fault_spool_degradation_transitions", "publish_fault_spool_status"]
