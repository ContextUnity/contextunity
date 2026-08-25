"""Temporal embedding enrichment transition tests."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import pytest
from contextunity.worker.jobs import embedding_enrichment as adapter
from contextunity.worker.jobs import embedding_enrichment_runtime as runtime
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingAttemptResult,
    EmbeddingBrainClient,
    EmbeddingClaimResult,
    EmbeddingEnrichmentResult,
    EmbeddingEnrichmentWorkflowRequest,
    EmbeddingFailureRequest,
    EmbeddingFailureResult,
    EmbeddingJobReference,
)


def _claim() -> EmbeddingClaimResult:
    return EmbeddingClaimResult(
        result=EmbeddingEnrichmentResult(status="completed", tenant_id="tenant-a", claimed=1),
        jobs=[
            EmbeddingJobReference(
                job_id="job-1",
                cell_id="cell-1",
                content_hash="sha256:one",
                profile="default",
                lease_id="lease-1",
                attempt=1,
            )
        ],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("transition", "expected_status", "expected_reason", "expected_failed", "expected_dlq"),
    [
        (EmbeddingFailureResult(status="failed", reason="brain_unavailable"), "failed", "brain_unavailable", 0, 0),
        (EmbeddingFailureResult(status="rejected", reason="stale_lease"), "rejected", "stale_lease", 0, 0),
        (
            EmbeddingFailureResult(status="completed", reason="dlq_write_failed"),
            "completed",
            "dlq_write_failed",
            1,
            0,
        ),
    ],
)
async def test_temporal_workflow_consumes_typed_failure_transition(
    monkeypatch: pytest.MonkeyPatch,
    transition: EmbeddingFailureResult,
    expected_status: str,
    expected_reason: str | None,
    expected_failed: int,
    expected_dlq: int,
) -> None:
    execute = AsyncMock(
        side_effect=[
            _claim(),
            EmbeddingAttemptResult(status="retryable", error_code="dimension_mismatch"),
            transition,
        ]
    )
    monkeypatch.setattr(adapter.workflow, "execute_activity", execute)

    result = await adapter.EmbeddingEnrichmentSweepWorkflow().run(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=1.0,
        )
    )

    assert result.status == expected_status
    assert result.reason == expected_reason
    assert result.failed == expected_failed
    assert result.dlq_events == expected_dlq


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "expected_status", "expected_reason"),
    [
        (EmbeddingAttemptResult(status="rejected", error_code="stale_lease"), "rejected", "stale_lease"),
        (
            EmbeddingAttemptResult(status="retryable", error_code="invalid_brain_response"),
            "failed",
            "invalid_brain_response",
        ),
    ],
)
async def test_temporal_workflow_stops_without_retry_or_fail_mutation(
    monkeypatch: pytest.MonkeyPatch,
    outcome: EmbeddingAttemptResult,
    expected_status: str,
    expected_reason: str,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(
            embedding_enrichment=SimpleNamespace(enabled=True),
            worker_tenants="tenant-a",
        ),
    )

    class _Brain:
        def __init__(self) -> None:
            self.failures: list[str] = []

        async def fail_cell_embedding_job(self, **kwargs: str) -> dict[str, str]:
            self.failures.append(kwargs["error_code"])
            return {"status": "failed"}

    brain = _Brain()
    attempts = 0

    async def _execute(activity_fn: object, *, args: list[object], **kwargs: object) -> object:
        nonlocal attempts
        if activity_fn is adapter.claim_embedding_jobs_activity:
            return _claim()
        if activity_fn is adapter.attempt_embedding_job_activity:
            attempts += 1
            return outcome
        request = cast(EmbeddingFailureRequest, args[0])
        return await runtime.fail_embedding_job(
            request,
            error_code=request.error_code,
            brain=cast(EmbeddingBrainClient, brain),
        )

    execute = AsyncMock(side_effect=_execute)
    sleep = AsyncMock()
    monkeypatch.setattr(adapter.workflow, "execute_activity", execute)
    monkeypatch.setattr(adapter.workflow, "sleep", sleep)

    result = await adapter.EmbeddingEnrichmentSweepWorkflow().run(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=3,
            initial_backoff_seconds=1.0,
        )
    )

    assert result.status == expected_status
    assert result.reason == expected_reason
    assert attempts == 1
    assert brain.failures == []
    sleep.assert_not_awaited()
