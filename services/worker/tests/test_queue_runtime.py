"""Behavioral checks for bounded tenant consumption."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingAttemptRequest,
    EmbeddingEnrichmentRequest,
    EmbeddingEnrichmentWorkflowRequest,
    EmbeddingJobReference,
)
from contextunity.worker.jobs.embedding_enrichment_runtime import (
    attempt_embedding_job,
    claim_embedding_jobs,
    fail_embedding_job,
    is_terminal_error,
    run_embedding_enrichment,
)
from pydantic import ValidationError


def test_claim_reference_accepts_full_wire_shape_and_rejects_content() -> None:
    reference = EmbeddingJobReference.model_validate(
        {
            "job_id": "job-1",
            "cell_id": "cell-1",
            "content_hash": "sha256:one",
            "profile": "default",
            "lease_id": "lease-1",
            "attempt": 1,
        }
    )

    assert reference.cell_id == "cell-1"
    with pytest.raises(ValidationError):
        EmbeddingJobReference.model_validate(
            {**reference.model_dump(), "content": "must not cross the Worker boundary"}
        )


class _Brain:
    """Small seam fake returning reference-only responses."""

    def __init__(self, statuses: list[str]) -> None:
        self.statuses = iter(statuses)
        self.claim_calls = 0
        self.failures: list[str] = []

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[dict[str, object]]:
        self.claim_calls += 1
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

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> dict[str, str]:
        return {"status": next(self.statuses), "error_code": "provider_failure"}

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> dict[str, str]:
        self.failures.append(error_code)
        return {"status": "failed"}


def _config(tmp_path, *, tenants: str = "tenant-a") -> SimpleNamespace:
    return SimpleNamespace(
        embedding_enrichment=SimpleNamespace(
            enabled=True,
            batch_size=1,
            max_attempts=2,
            initial_backoff_seconds=0.001,
            dlq_path=str(tmp_path / "events.jsonl"),
        ),
        worker_tenants=tenants,
        brain_url="unused",
    )


@pytest.mark.asyncio
async def test_reserved_tenant_is_rejected_before_brain_call(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Reserved tenants fail closed before the client is touched."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _Brain(["ready"])
    result, jobs = await claim_embedding_jobs(EmbeddingEnrichmentRequest(tenant_id="_test"), brain=brain)
    assert result.status == "rejected"
    assert jobs == []
    assert brain.claim_calls == 0


@pytest.mark.asyncio
async def test_documentation_tenant_can_claim_valid_reference_job(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """The Worker accepts `_doc` only after Brain has issued a reference job."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path, tenants="_doc"))
    result, jobs = await claim_embedding_jobs(EmbeddingEnrichmentRequest(tenant_id="_doc"), brain=_Brain(["ready"]))
    assert result.status == "completed"
    assert [(job.job_id, job.lease_id) for job in jobs] == [("job-1", "lease-1")]


@pytest.mark.asyncio
async def test_dimension_mismatch_is_terminal_and_dlq_has_no_raw_content(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Configuration mismatch fails once rather than retrying provider work."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _Brain(["retryable"])
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")
    outcome = await attempt_embedding_job(request, brain=brain)
    assert outcome.status == "retryable"
    assert is_terminal_error("dimension_mismatch") is True
    assert is_terminal_error("content_missing") is True
    written = await fail_embedding_job(request, error_code="dimension_mismatch", brain=brain)
    payload = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert written is True
    assert brain.failures == ["dimension_mismatch"]
    assert "embedding_generation_failed" in payload
    assert "raw secret content" not in payload


@pytest.mark.asyncio
async def test_local_batch_reuses_and_closes_one_owned_brain_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """PATH L owns one tenant-bound client for claim and all attempts."""
    import contextunity.worker.config as config
    from contextunity.worker.jobs import embedding_enrichment_runtime as runtime

    class _OwnedBrain(_Brain):
        def __init__(self) -> None:
            super().__init__(["ready"])
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    client = _OwnedBrain()
    created = 0

    def create_client(_request: EmbeddingEnrichmentRequest) -> _OwnedBrain:
        nonlocal created
        created += 1
        return client

    monkeypatch.setattr(runtime, "_brain_client", create_client)

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=2,
            initial_backoff_seconds=0.001,
        )
    )

    assert result.status == "completed"
    assert result.ready == 1
    assert created == 1
    assert client.claim_calls == 1
    assert client.closed is True
