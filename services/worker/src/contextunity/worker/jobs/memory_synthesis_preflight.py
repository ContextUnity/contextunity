"""Fail-closed Brain embedding readiness preflight for synthesis."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from contextunity.core.dlq import DlqWriter
from contextunity.core.faults import UPSTREAM_FAULT
from contextunity.core.sdk.payload import get_str
from contextunity.core.service_health import ServiceDegradationCode, ServiceDegradationTransition
from contextunity.core.service_health.runtime import try_get_service_degradation_publisher

from .memory_synthesis_contracts import BrainSynthesisClient, MemorySynthesisResult
from .memory_synthesis_support import write_synthesis_dlq


def embedding_capability_degradation_transition(
    capability: Mapping[str, object],
) -> ServiceDegradationTransition | None:
    """Map only the closed successful Brain capability states."""
    enabled = capability.get("enabled")
    available = capability.get("vector_backend_available")
    status = capability.get("status")
    state: Literal["active", "recovered"] | None = None
    if enabled is False:
        state = "recovered"
    elif enabled is True and status == "ready":
        state = "recovered"
    elif enabled is True and available is False and status == "unavailable":
        state = "active"
    if state is None:
        return None
    return ServiceDegradationTransition(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        state=state,
    )


async def embedding_preflight_result(
    *,
    client: BrainSynthesisClient,
    writer: DlqWriter,
    tenant_id: str,
    run_id: str,
) -> MemorySynthesisResult | None:
    """Return a terminal result when Brain cannot durably enrich new cells."""
    try:
        capability = await client.get_embedding_capability(tenant_id=tenant_id)
    except Exception as exc:
        await write_synthesis_dlq(
            writer,
            exc=exc,
            event_type="synthesis_failed",
            error_code="memory_synthesis.embedding_preflight_failed",
            tenant_id=tenant_id,
            run_id=run_id,
            retryable=True,
            fault_class=UPSTREAM_FAULT,
            metadata={},
        )
        return MemorySynthesisResult(
            status="failed",
            tenant_id=tenant_id,
            run_id=run_id,
            reason="brain_unavailable",
            dlq_events=1,
        )
    transition = embedding_capability_degradation_transition(capability)
    publisher = try_get_service_degradation_publisher("worker")
    if transition is not None and publisher is not None:
        _ = publisher.submit(transition)
    if get_str(capability, "status") == "ready":
        return None
    reason_code = get_str(capability, "reason_code") or "embedding_unavailable"
    await write_synthesis_dlq(
        writer,
        exc=RuntimeError(reason_code),
        event_type="synthesis_rejected",
        error_code="memory_synthesis.embedding_unavailable",
        tenant_id=tenant_id,
        run_id=run_id,
        retryable=False,
        fault_class=UPSTREAM_FAULT,
        metadata={"reason_code": reason_code},
    )
    return MemorySynthesisResult(
        status="rejected",
        tenant_id=tenant_id,
        run_id=run_id,
        reason=reason_code,
        dlq_events=1,
    )


__all__ = [
    "embedding_capability_degradation_transition",
    "embedding_preflight_result",
]
