"""Operator policy and event helpers for Memory Synthesis."""

from __future__ import annotations

from contextunity.core.dlq import DlqWriter
from contextunity.core.faults import FaultClass, fault_event
from contextunity.core.narrowing import str_list_as_json
from contextunity.core.types import JsonDict
from contextunity.worker.core.tenant_gate import ordered_worker_tenants

from .memory_synthesis_contracts import (
    BrainSynthesisClient,
    MemorySynthesisCandidate,
    MemorySynthesisRequest,
    MemorySynthesisResult,
)

_tenant_rr_index = 0


def reset_tenant_round_robin() -> None:
    """Reset process-local tenant rotation for tests."""
    global _tenant_rr_index
    _tenant_rr_index = 0


def _next_scheduled_tenant(tenants: list[str]) -> str:
    global _tenant_rr_index
    if not tenants:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError("Memory Synthesis scheduling requires at least one WORKER_TENANTS entry")
    tenant = tenants[_tenant_rr_index % len(tenants)]
    _tenant_rr_index += 1
    return tenant


def runtime_request(request: MemorySynthesisRequest | None) -> MemorySynthesisRequest:
    """Resolve an explicit request or the next operator-owned scheduled request."""
    from contextunity.worker.config import get_config

    if request is not None:
        return request
    cfg = get_config()
    return MemorySynthesisRequest(
        tenant_id=_next_scheduled_tenant(ordered_worker_tenants(cfg.worker_tenants)),
        trigger_mode=cfg.memory_synthesis_trigger_mode,
        older_than_days=cfg.memory_synthesis_older_than_days,
        batch_size=cfg.memory_synthesis_batch_size,
    )


def workflow_request_for_tenant(tenant_id: str) -> JsonDict:
    """Build the operator-owned Temporal request for one tenant schedule."""
    from contextunity.worker.config import get_config

    cfg = get_config()
    return MemorySynthesisRequest(
        tenant_id=tenant_id,
        trigger_mode=cfg.memory_synthesis_trigger_mode,
        older_than_days=cfg.memory_synthesis_older_than_days,
        batch_size=cfg.memory_synthesis_batch_size,
    ).model_dump()


def default_cli_tenant() -> str | None:
    """Return the sole allowlisted Worker tenant, if configured."""
    from contextunity.worker.config import get_config

    tenants = ordered_worker_tenants(get_config().worker_tenants)
    if not tenants:
        return None
    from contextunity.core.authz import resolve_single_tenant_scope

    return resolve_single_tenant_scope(tenants, boundary="Worker CLI")


def rejected_result(request: MemorySynthesisRequest, run_id: str, reason: str) -> MemorySynthesisResult:
    """Build a policy-rejected synthesis result."""
    return MemorySynthesisResult(
        status="rejected",
        tenant_id=request.tenant_id,
        run_id=run_id,
        reason=reason,
        dry_run=request.dry_run,
    )


async def write_synthesis_dlq(
    dlq_writer: DlqWriter,
    *,
    exc: BaseException,
    event_type: str,
    error_code: str,
    tenant_id: str,
    run_id: str,
    retryable: bool,
    fault_class: FaultClass,
    metadata: JsonDict,
    content_hash: str | None = None,
) -> None:
    """Write a redacted typed synthesis failure envelope."""
    await dlq_writer.write(
        fault_event(
            exc=exc,
            event_type=event_type,
            error_code=error_code,
            tenant_id=tenant_id,
            graph_run_id=run_id,
            content_hash=content_hash,
            retryable=retryable,
            provenance=["worker.memory_synthesis"],
            fault_class=fault_class,
            service="ContextWorker",
            component="memory_synthesis",
            phase=3,
            metadata=metadata,
        )
    )


async def update_synthesis_synapses(
    brain: BrainSynthesisClient,
    accepted: list[MemorySynthesisCandidate],
    run_id: str,
) -> int:
    """Apply one idempotent Q update per referenced Synapse."""
    by_synapse: dict[str, list[str]] = {}
    for candidate in accepted:
        for synapse_id in candidate.source_synapse_ids:
            by_synapse.setdefault(synapse_id, []).append(candidate.content_hash)
    for synapse_id, content_hashes in by_synapse.items():
        metadata: JsonDict = {
            "source": "memory_synthesis",
            "content_hashes": str_list_as_json(sorted(set(content_hashes))),
        }
        await brain.update_synapse_q(
            synapse_id=synapse_id,
            q_action=0.65,
            q_hypothesis=0.65,
            q_relevance=0.75,
            status="confirmed",
            event_id=f"{run_id}:synapse:{synapse_id}",
            metadata=metadata,
        )
    return len(by_synapse)


__all__ = [
    "default_cli_tenant",
    "rejected_result",
    "reset_tenant_round_robin",
    "runtime_request",
    "update_synthesis_synapses",
    "workflow_request_for_tenant",
    "write_synthesis_dlq",
]
