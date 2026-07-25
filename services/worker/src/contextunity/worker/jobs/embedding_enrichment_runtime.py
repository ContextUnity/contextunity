"""Embedding enrichment runtime (``run_embedding_enrichment``)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.faults import UPSTREAM_FAULT, fault_event
from contextunity.core.sdk import BrainClient
from contextunity.worker.core.brain_token import create_brain_client
from contextunity.worker.core.tenant_gate import (
    is_reserved_worker_tenant,
    worker_tenants,
)

from .embedding_enrichment_contracts import (
    EmbeddingAttemptRequest,
    EmbeddingAttemptResult,
    EmbeddingBrainClient,
    EmbeddingEnrichmentRequest,
    EmbeddingEnrichmentResult,
    EmbeddingEnrichmentWorkflowRequest,
    EmbeddingJobReference,
)

SleepFn = Callable[[float], Awaitable[None]]
ActiveGuard = Callable[[], bool]


def _write_contract_changed(
    request: EmbeddingEnrichmentWorkflowRequest,
    *,
    claimed: int = 0,
    ready: int = 0,
    skipped: int = 0,
    failed: int = 0,
    dlq_events: int = 0,
) -> EmbeddingEnrichmentResult:
    """Return a redacted fail-closed result without another Brain mutation."""
    return EmbeddingEnrichmentResult(
        status="failed",
        tenant_id=request.tenant_id,
        claimed=claimed,
        ready=ready,
        skipped=skipped,
        failed=failed,
        dlq_events=dlq_events,
        reason="write_contract_changed",
    )


_BRAIN_UNAVAILABLE = (OSError, PlatformServiceError, RuntimeError, TimeoutError)
_TERMINAL_ERROR_CODES = frozenset({"dimension_mismatch", "configuration_invalid", "content_missing"})


@dataclass(frozen=True, slots=True)
class EmbeddingAttemptDecision:
    """Engine-neutral action after one provider attempt."""

    action: Literal["ready", "skipped", "retry", "fail"]
    error_code: str


def _validate_request(request: EmbeddingEnrichmentRequest) -> EmbeddingEnrichmentResult | None:
    """Reject disabled or unauthorized tenant work before any Brain call."""
    from contextunity.worker.config import get_config

    cfg = get_config()
    if not cfg.embedding_enrichment.enabled:
        return EmbeddingEnrichmentResult(status="skipped", tenant_id=request.tenant_id, reason="disabled")
    tenants = worker_tenants(cfg.worker_tenants)
    if not tenants:
        return EmbeddingEnrichmentResult(
            status="rejected", tenant_id=request.tenant_id, reason="worker_tenants_required"
        )
    if is_reserved_worker_tenant(request.tenant_id, allow_documentation=True):
        return EmbeddingEnrichmentResult(status="rejected", tenant_id=request.tenant_id, reason="reserved_tenant")
    if request.tenant_id not in tenants:
        return EmbeddingEnrichmentResult(status="rejected", tenant_id=request.tenant_id, reason="tenant_not_allowed")
    return None


def _brain_client(request: EmbeddingEnrichmentRequest) -> BrainClient:
    """Create a tenant-bound Worker client with no caller-provided endpoint."""
    from contextunity.worker.config import get_config

    cfg = get_config()
    return create_brain_client(
        host=cfg.brain_url,
        allowed_tenants=(request.tenant_id,),
    )


async def _write_dlq(writer: LocalFileDlqWriter, *, tenant_id: str, job_id: str, error_code: str) -> None:
    """Write one redacted terminal DLQ-0 event."""
    await writer.write(
        fault_event(
            exc=ValueError("embedding generation failed"),
            event_type="embedding_generation_failed",
            error_code=error_code,
            tenant_id=tenant_id,
            graph_run_id=job_id,
            retryable=False,
            provenance=["worker.embedding_enrichment"],
            fault_class=UPSTREAM_FAULT,
            service="ContextWorker",
            component="embedding_enrichment",
            phase=3,
            metadata={"job_id": job_id, "event_id": f"{job_id}:failed"},
        )
    )


def workflow_request_for_tenant(tenant_id: str) -> EmbeddingEnrichmentWorkflowRequest:
    """Snapshot operator retry policy before entering deterministic workflow code."""
    from contextunity.worker.config import get_config

    cfg = get_config().embedding_enrichment
    return EmbeddingEnrichmentWorkflowRequest(
        tenant_id=tenant_id,
        max_attempts=cfg.max_attempts,
        initial_backoff_seconds=cfg.initial_backoff_seconds,
    )


async def claim_embedding_jobs(
    request: EmbeddingEnrichmentRequest, *, brain: EmbeddingBrainClient | None = None
) -> tuple[EmbeddingEnrichmentResult, list[EmbeddingJobReference]]:
    """Claim one bounded batch without provider work or retry waiting."""
    rejected = _validate_request(request)
    if rejected is not None:
        return rejected, []
    from contextunity.worker.config import get_config

    if brain is None:
        owned_client = _brain_client(request)
        client: EmbeddingBrainClient = owned_client
    else:
        owned_client = None
        client = brain
    try:
        jobs = await client.claim_cell_embedding_jobs(
            tenant_id=request.tenant_id,
            limit=get_config().embedding_enrichment.batch_size,
        )
    except _BRAIN_UNAVAILABLE:
        return EmbeddingEnrichmentResult(status="failed", tenant_id=request.tenant_id, reason="brain_unavailable"), []
    finally:
        if owned_client is not None:
            await owned_client.close()
    return (
        EmbeddingEnrichmentResult(status="completed", tenant_id=request.tenant_id, claimed=len(jobs)),
        [EmbeddingJobReference.model_validate(job) for job in jobs],
    )


async def attempt_embedding_job(
    request: EmbeddingAttemptRequest, *, brain: EmbeddingBrainClient | None = None
) -> EmbeddingAttemptResult:
    """Execute exactly one provider attempt; this activity never sleeps or retries."""
    rejected = _validate_request(request)
    if rejected is not None:
        return EmbeddingAttemptResult(status="rejected", error_code=rejected.reason)
    if brain is None:
        owned_client = _brain_client(request)
        client: EmbeddingBrainClient = owned_client
    else:
        owned_client = None
        client = brain
    try:
        outcome = await client.embed_claimed_cell(
            tenant_id=request.tenant_id, job_id=request.job_id, lease_id=request.lease_id
        )
    except _BRAIN_UNAVAILABLE:
        return EmbeddingAttemptResult(status="retryable", error_code="brain_unavailable")
    finally:
        if owned_client is not None:
            await owned_client.close()
    status = outcome.get("status")
    error_code = outcome.get("error_code") or outcome.get("reason_code")
    if status not in {"ready", "skipped", "retryable", "rejected"}:
        return EmbeddingAttemptResult(status="retryable", error_code="invalid_brain_response")
    return EmbeddingAttemptResult.model_validate(
        {"status": status, "error_code": error_code if isinstance(error_code, str) else None}
    )


async def fail_embedding_job(
    request: EmbeddingAttemptRequest,
    *,
    error_code: str,
    brain: EmbeddingBrainClient | None = None,
) -> bool:
    """Record one terminal failure and emit its redacted DLQ event."""
    rejected = _validate_request(request)
    if rejected is not None:
        return False
    from contextunity.worker.config import get_config

    if brain is None:
        owned_client = _brain_client(request)
        client: EmbeddingBrainClient = owned_client
    else:
        owned_client = None
        client = brain
    try:
        await client.fail_cell_embedding_job(
            tenant_id=request.tenant_id,
            job_id=request.job_id,
            lease_id=request.lease_id,
            error_code=error_code,
        )
        await _write_dlq(
            LocalFileDlqWriter(get_config().embedding_enrichment.dlq_path),
            tenant_id=request.tenant_id,
            job_id=request.job_id,
            error_code=error_code,
        )
    except _BRAIN_UNAVAILABLE:
        return False
    finally:
        if owned_client is not None:
            await owned_client.close()
    return True


def is_terminal_error(error_code: str | None) -> bool:
    """Identify fail-closed provider/configuration errors that must not spin."""
    return error_code in _TERMINAL_ERROR_CODES


def decide_embedding_attempt(
    outcome: EmbeddingAttemptResult,
    *,
    previous_error: str,
    attempt_index: int,
    max_attempts: int,
) -> EmbeddingAttemptDecision:
    """Apply the shared retry/terminal policy used by both Worker engines."""
    error_code = outcome.error_code or previous_error
    if outcome.status == "ready":
        return EmbeddingAttemptDecision(action="ready", error_code=error_code)
    if outcome.status == "skipped":
        return EmbeddingAttemptDecision(action="skipped", error_code=error_code)
    if is_terminal_error(error_code) or attempt_index + 1 >= max_attempts:
        return EmbeddingAttemptDecision(action="fail", error_code=error_code)
    return EmbeddingAttemptDecision(action="retry", error_code=error_code)


async def run_embedding_enrichment(
    request: EmbeddingEnrichmentWorkflowRequest,
    *,
    brain: EmbeddingBrainClient | None = None,
    sleep: SleepFn | None = None,
    active_guard: ActiveGuard | None = None,
) -> EmbeddingEnrichmentResult:
    """Claim, attempt, and fail one tenant embedding batch."""
    rejected = _validate_request(request)
    if rejected is not None:
        return rejected
    if brain is not None:
        return await _consume_embedding_batch(
            request,
            brain=brain,
            sleep=sleep,
            active_guard=active_guard,
        )

    owned_client = _brain_client(request)
    try:
        return await _consume_embedding_batch(
            request,
            brain=owned_client,
            sleep=sleep,
            active_guard=active_guard,
        )
    finally:
        await owned_client.close()


async def _consume_embedding_batch(
    request: EmbeddingEnrichmentWorkflowRequest,
    *,
    brain: EmbeddingBrainClient,
    sleep: SleepFn | None,
    active_guard: ActiveGuard | None,
) -> EmbeddingEnrichmentResult:
    """Consume one batch through a caller-owned tenant-bound Brain client."""
    if active_guard is not None and not active_guard():
        return _write_contract_changed(request)
    claim_summary, jobs = await claim_embedding_jobs(
        EmbeddingEnrichmentRequest(tenant_id=request.tenant_id),
        brain=brain,
    )
    if claim_summary.status != "completed":
        return claim_summary

    sleeper: SleepFn = sleep if sleep is not None else asyncio.sleep
    ready = 0
    skipped = 0
    failed = 0
    dlq_events = 0

    for job_ref in jobs:
        attempt_req = EmbeddingAttemptRequest(
            tenant_id=request.tenant_id,
            job_id=job_ref.job_id,
            lease_id=job_ref.lease_id,
        )
        last_error = "provider_failure"
        for attempt_idx in range(request.max_attempts):
            if active_guard is not None and not active_guard():
                return _write_contract_changed(
                    request,
                    claimed=claim_summary.claimed,
                    ready=ready,
                    skipped=skipped,
                    failed=failed,
                    dlq_events=dlq_events,
                )
            outcome = await attempt_embedding_job(attempt_req, brain=brain)
            decision = decide_embedding_attempt(
                outcome,
                previous_error=last_error,
                attempt_index=attempt_idx,
                max_attempts=request.max_attempts,
            )
            last_error = decision.error_code
            if decision.action == "ready":
                ready += 1
                break
            if decision.action == "skipped":
                skipped += 1
                break
            if decision.action == "fail":
                if active_guard is not None and not active_guard():
                    return _write_contract_changed(
                        request,
                        claimed=claim_summary.claimed,
                        ready=ready,
                        skipped=skipped,
                        failed=failed,
                        dlq_events=dlq_events,
                    )
                written = await fail_embedding_job(
                    attempt_req,
                    error_code=last_error,
                    brain=brain,
                )
                failed += 1
                if written:
                    dlq_events += 1
                break
            await sleeper(request.initial_backoff_seconds * (2**attempt_idx))

    return EmbeddingEnrichmentResult(
        status="completed",
        tenant_id=request.tenant_id,
        claimed=claim_summary.claimed,
        ready=ready,
        skipped=skipped,
        failed=failed,
        dlq_events=dlq_events,
    )


__all__ = [
    "EmbeddingAttemptDecision",
    "attempt_embedding_job",
    "claim_embedding_jobs",
    "decide_embedding_attempt",
    "fail_embedding_job",
    "is_terminal_error",
    "run_embedding_enrichment",
    "workflow_request_for_tenant",
]
