"""Temporal adapter for embedding enrichment."""

from __future__ import annotations

from datetime import timedelta

from contextunity.worker.core.registry import WorkerRegistry
from temporalio import activity, workflow
from temporalio.common import RetryPolicy

from .embedding_enrichment_contracts import (
    EmbeddingAttemptRequest,
    EmbeddingAttemptResult,
    EmbeddingClaimResult,
    EmbeddingEnrichmentRequest,
    EmbeddingEnrichmentResult,
    EmbeddingEnrichmentWorkflowRequest,
    EmbeddingFailureRequest,
    EmbeddingFailureResult,
)
from .embedding_enrichment_runtime import (
    attempt_embedding_job,
    claim_embedding_jobs,
    decide_embedding_attempt,
    fail_embedding_job,
    workflow_request_for_tenant,
)

_ACTIVITY_RETRY = RetryPolicy(maximum_attempts=1)


@activity.defn(name="contextunity.worker.embedding_enrichment.claim")
async def claim_embedding_jobs_activity(
    request: EmbeddingEnrichmentRequest,
) -> EmbeddingClaimResult:
    """Claim one bounded reference-only batch through Brain."""
    result, jobs = await claim_embedding_jobs(request)
    return EmbeddingClaimResult(result=result, jobs=jobs)


@activity.defn(name="contextunity.worker.embedding_enrichment.attempt")
async def attempt_embedding_job_activity(
    request: EmbeddingAttemptRequest,
) -> EmbeddingAttemptResult:
    """Run one Brain-owned provider attempt without retry waiting."""
    return await attempt_embedding_job(request)


@activity.defn(name="contextunity.worker.embedding_enrichment.fail")
async def fail_embedding_job_activity(
    request: EmbeddingFailureRequest,
) -> EmbeddingFailureResult:
    """Record terminal failure and one redacted DLQ event."""
    written = await fail_embedding_job(request, error_code=request.error_code)
    return EmbeddingFailureResult(dlq_written=written)


@workflow.defn(name="EmbeddingEnrichmentSweepWorkflow")
class EmbeddingEnrichmentSweepWorkflow:
    """Run deterministic retry timing around Brain-owned attempt activities."""

    @workflow.run
    async def run(self, request: EmbeddingEnrichmentWorkflowRequest) -> EmbeddingEnrichmentResult:
        """Run one tenant sweep with Temporal-owned bounded retry timing."""
        claim = await workflow.execute_activity(
            claim_embedding_jobs_activity,
            args=[EmbeddingEnrichmentRequest(tenant_id=request.tenant_id)],
            start_to_close_timeout=timedelta(minutes=2),
            retry_policy=_ACTIVITY_RETRY,
        )
        result = claim.result
        if result.status != "completed":
            return result
        for reference in claim.jobs:
            attempt_request = EmbeddingAttemptRequest(
                tenant_id=request.tenant_id,
                job_id=reference.job_id,
                lease_id=reference.lease_id,
            )
            error_code = "provider_failure"
            for attempt in range(request.max_attempts):
                outcome = await workflow.execute_activity(
                    attempt_embedding_job_activity,
                    args=[attempt_request],
                    start_to_close_timeout=timedelta(minutes=5),
                    retry_policy=_ACTIVITY_RETRY,
                )
                decision = decide_embedding_attempt(
                    outcome,
                    previous_error=error_code,
                    attempt_index=attempt,
                    max_attempts=request.max_attempts,
                )
                error_code = decision.error_code
                if decision.action == "ready":
                    result.ready += 1
                    break
                if decision.action == "skipped":
                    result.skipped += 1
                    break
                if decision.action == "fail":
                    failed = await workflow.execute_activity(
                        fail_embedding_job_activity,
                        args=[EmbeddingFailureRequest(**attempt_request.model_dump(), error_code=error_code)],
                        start_to_close_timeout=timedelta(minutes=2),
                        retry_policy=_ACTIVITY_RETRY,
                    )
                    result.failed += 1
                    if failed.dlq_written:
                        result.dlq_events += 1
                    break
                await workflow.sleep(timedelta(seconds=request.initial_backoff_seconds * (2**attempt)))
        return result


def register_all(registry: WorkerRegistry) -> None:
    """Register the embedding enrichment queue (workflow + shared-core activity)."""
    registry.register(
        name="embedding-enrichment",
        queue="embedding-enrichment",
        workflows=[EmbeddingEnrichmentSweepWorkflow],
        activities=[
            claim_embedding_jobs_activity,
            attempt_embedding_job_activity,
            fail_embedding_job_activity,
        ],
    )


__all__ = [
    "EmbeddingEnrichmentRequest",
    "EmbeddingEnrichmentResult",
    "EmbeddingEnrichmentSweepWorkflow",
    "EmbeddingEnrichmentWorkflowRequest",
    "attempt_embedding_job_activity",
    "claim_embedding_jobs_activity",
    "fail_embedding_job_activity",
    "register_all",
    "workflow_request_for_tenant",
]
