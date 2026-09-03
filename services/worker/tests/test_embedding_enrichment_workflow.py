"""Composed embedding-enrichment retry behavior."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.jobs.embedding_enrichment_contracts import EmbeddingEnrichmentWorkflowRequest
from contextunity.worker.jobs.embedding_enrichment_runtime import run_embedding_enrichment


class _RetryThenReadyBrain:
    """Script the public runtime boundary through one retry and one success."""

    def __init__(self) -> None:
        self.attempt_requests: list[tuple[str, str, str]] = []
        self.failure_requests: list[tuple[str, str, str, str]] = []

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[ContextUnitPayload]:
        assert (tenant_id, limit) == ("tenant-a", 1)
        return [
            {
                "job_id": "job-1",
                "cell_id": "cell-1",
                "content_hash": "sha256:one",
                "profile": "default",
                "lease_id": "lease-1",
                "attempt": 1,
            }
        ]

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload:
        self.attempt_requests.append((tenant_id, job_id, lease_id))
        if len(self.attempt_requests) == 1:
            return {"status": "retryable", "error_code": "provider_failure"}
        return {"status": "ready"}

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> ContextUnitPayload:
        self.failure_requests.append((tenant_id, job_id, lease_id, error_code))
        raise AssertionError("retry followed by ready must not record a terminal failure")


def _config(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        embedding_enrichment=SimpleNamespace(
            enabled=True,
            batch_size=1,
            max_attempts=2,
            initial_backoff_seconds=0.25,
            dlq_path=str(tmp_path / "events.jsonl"),
        ),
        worker_tenants="tenant-a",
        brain_url="unused",
    )


@pytest.mark.asyncio
async def test_runtime_retries_same_job_with_backoff_before_ready(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The public consumer honors retry decisions before reattempting the leased job."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _RetryThenReadyBrain()
    delays: list[float] = []

    async def record_backoff(seconds: float) -> None:
        delays.append(seconds)

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=2,
            initial_backoff_seconds=0.25,
        ),
        brain=brain,
        sleep=record_backoff,
    )

    assert result.status == "completed"
    assert result.claimed == 1
    assert result.ready == 1
    assert result.failed == 0
    assert brain.attempt_requests == [("tenant-a", "job-1", "lease-1")] * 2
    assert delays == [0.25]
    assert brain.failure_requests == []
