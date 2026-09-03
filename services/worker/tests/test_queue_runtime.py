"""Behavioral checks for bounded tenant consumption."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import grpc
import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingAttemptRequest,
    EmbeddingEnrichmentRequest,
    EmbeddingEnrichmentWorkflowRequest,
    EmbeddingFailureResult,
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

_JOB: ContextUnitPayload = {
    "job_id": "job-1",
    "cell_id": "cell-1",
    "content_hash": "sha256:one",
    "profile": "default",
    "lease_id": "lease-1",
    "attempt": 1,
}


def test_claim_reference_accepts_full_wire_shape_and_rejects_content() -> None:
    reference = EmbeddingJobReference.model_validate(_JOB)

    assert reference.cell_id == "cell-1"
    with pytest.raises(ValidationError):
        EmbeddingJobReference.model_validate(
            {**reference.model_dump(), "content": "must not cross the Worker boundary"}
        )


class _Brain:
    """Typed structural fake for the Worker Brain-client protocol."""

    def __init__(
        self,
        statuses: list[str] | None = None,
        *,
        error_code: str = "provider_failure",
        error: Exception | None = None,
        attempt_response: ContextUnitPayload | None = None,
        failure_response: ContextUnitPayload | None = None,
        failure_error: Exception | None = None,
    ) -> None:
        self.statuses = iter(statuses or [])
        self.error_code = error_code
        self.error = error
        self.attempt_response = attempt_response
        self.failure_response = failure_response
        self.failure_error = failure_error
        self.claim_calls = 0
        self.attempts = 0
        self.failures: list[str] = []
        self.closed = False

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[ContextUnitPayload]:
        self.claim_calls += 1
        if self.error is not None:
            raise self.error
        return [_JOB]

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload:
        self.attempts += 1
        if self.error is not None:
            raise self.error
        if self.attempt_response is not None:
            return self.attempt_response
        return {"status": next(self.statuses), "error_code": self.error_code}

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> ContextUnitPayload:
        self.failures.append(error_code)
        if self.error is not None:
            raise self.error
        if self.failure_error is not None:
            raise self.failure_error
        if self.failure_response is not None:
            return self.failure_response
        return {"status": "failed"}

    async def close(self) -> None:
        self.closed = True


def _config(tmp_path: Path, *, tenants: str = "tenant-a", dlq_path: Path | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        embedding_enrichment=SimpleNamespace(
            enabled=True,
            batch_size=1,
            max_attempts=2,
            initial_backoff_seconds=0.001,
            dlq_path=str(dlq_path or tmp_path / "events.jsonl"),
        ),
        worker_tenants=tenants,
        brain_url="unused",
    )


@pytest.mark.asyncio
async def test_reserved_tenant_is_rejected_before_brain_call(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Reserved tenants fail closed before the client is touched."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _Brain(["ready"])
    result, jobs = await claim_embedding_jobs(EmbeddingEnrichmentRequest(tenant_id="_test"), brain=brain)
    assert result.status == "rejected"
    assert jobs == []
    assert brain.claim_calls == 0


@pytest.mark.asyncio
async def test_documentation_tenant_can_claim_valid_reference_job(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The Worker accepts `_doc` only after Brain has issued a reference job."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path, tenants="_doc"))
    result, jobs = await claim_embedding_jobs(EmbeddingEnrichmentRequest(tenant_id="_doc"), brain=_Brain(["ready"]))
    assert result.status == "completed"
    assert [(job.job_id, job.lease_id) for job in jobs] == [("job-1", "lease-1")]


class _RpcError(grpc.RpcError):
    def __init__(self, status: grpc.StatusCode) -> None:
        self.status = status

    def code(self) -> grpc.StatusCode:
        return self.status


def _platform_error(status: grpc.StatusCode) -> PlatformServiceError:
    error = PlatformServiceError(status.name.lower())
    error.__cause__ = _RpcError(status)
    return error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(_platform_error(grpc.StatusCode.UNAVAILABLE), id="unavailable"),
        pytest.param(_platform_error(grpc.StatusCode.DEADLINE_EXCEEDED), id="deadline-exceeded"),
        pytest.param(TimeoutError("timeout"), id="timeout"),
    ],
)
async def test_claim_handles_transient_brain_failures(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    error: Exception,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    result, jobs = await claim_embedding_jobs(
        EmbeddingEnrichmentRequest(tenant_id="tenant-a"),
        brain=_Brain(error=error),
    )

    assert result.reason == "brain_unavailable"
    assert jobs == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(_platform_error(grpc.StatusCode.UNAUTHENTICATED), id="unauthenticated"),
        pytest.param(_platform_error(grpc.StatusCode.PERMISSION_DENIED), id="permission-denied"),
        pytest.param(RuntimeError("runtime"), id="runtime-error"),
        pytest.param(OSError("os"), id="os-error"),
    ],
)
async def test_claim_propagates_non_transient_brain_failures(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    error: Exception,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    with pytest.raises(type(error), match=str(error)):
        await claim_embedding_jobs(
            EmbeddingEnrichmentRequest(tenant_id="tenant-a"),
            brain=_Brain(error=error),
        )


@pytest.mark.asyncio
async def test_attempt_handles_transient_and_propagates_non_transient_brain_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")

    outcome = await attempt_embedding_job(
        request,
        brain=_Brain(error=_platform_error(grpc.StatusCode.DEADLINE_EXCEEDED)),
    )
    assert outcome.status == "retryable"
    assert outcome.error_code == "brain_unavailable"

    with pytest.raises(RuntimeError, match="runtime"):
        await attempt_embedding_job(request, brain=_Brain(error=RuntimeError("runtime")))


@pytest.mark.asyncio
async def test_fail_handles_transient_and_propagates_non_transient_brain_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")

    result = await fail_embedding_job(
        request,
        error_code="provider_failure",
        brain=_Brain(error=_platform_error(grpc.StatusCode.UNAVAILABLE)),
    )
    assert result == EmbeddingFailureResult(status="failed", reason="brain_unavailable")

    with pytest.raises(OSError, match="os"):
        await fail_embedding_job(
            request,
            error_code="provider_failure",
            brain=_Brain(error=OSError("os")),
        )


@pytest.mark.asyncio
async def test_fail_rejects_stale_and_malformed_brain_transitions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")

    stale = await fail_embedding_job(
        request,
        error_code="provider_failure",
        brain=_Brain(failure_response={"status": "skipped", "reason_code": "stale_lease"}),
    )
    malformed = await fail_embedding_job(
        request,
        error_code="provider_failure",
        brain=_Brain(failure_response={"status": "ready"}),
    )

    assert stale == EmbeddingFailureResult(status="rejected", reason="stale_lease")
    assert malformed == EmbeddingFailureResult(status="failed", reason="invalid_brain_response")
    assert not (tmp_path / "events.jsonl").exists()


@pytest.mark.asyncio
async def test_fail_carries_request_validation_rejection(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _Brain([])
    result = await fail_embedding_job(
        EmbeddingAttemptRequest(tenant_id="tenant-b", job_id="job-1", lease_id="lease-1"),
        error_code="provider_failure",
        brain=brain,
    )

    assert result == EmbeddingFailureResult(status="rejected", reason="tenant_not_allowed")
    assert brain.failures == []


@pytest.mark.asyncio
async def test_confirmed_failure_survives_dlq_write_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path, dlq_path=tmp_path))
    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=0.001,
        ),
        brain=_Brain(["retryable"]),
    )

    assert result.status == "completed"
    assert result.reason == "dlq_write_failed"
    assert result.failed == 1
    assert result.dlq_events == 0


@pytest.mark.parametrize("dlq_written", [False, True])
def test_failure_result_deserializes_legacy_temporal_payload(dlq_written: bool) -> None:
    result = EmbeddingFailureResult.model_validate({"dlq_written": dlq_written})

    assert result == EmbeddingFailureResult(status="completed", dlq_written=dlq_written)


@pytest.mark.asyncio
async def test_run_reports_brain_unavailable_when_failure_mutation_is_not_recorded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=0.001,
        ),
        brain=_Brain(
            ["retryable"],
            failure_error=_platform_error(grpc.StatusCode.UNAVAILABLE),
        ),
    )

    assert result.status == "failed"
    assert result.reason == "brain_unavailable"
    assert result.claimed == 1
    assert result.failed == 0
    assert result.dlq_events == 0
    assert not (tmp_path / "events.jsonl").exists()


@pytest.mark.asyncio
async def test_local_batch_stops_rejected_when_failure_lease_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=0.001,
        ),
        brain=_Brain(
            ["retryable"],
            failure_response={"status": "skipped", "reason_code": "stale_lease"},
        ),
    )

    assert result.status == "rejected"
    assert result.reason == "stale_lease"
    assert result.failed == 0
    assert result.dlq_events == 0
    assert not (tmp_path / "events.jsonl").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "expected_status", "expected_reason"),
    [
        ({"status": "rejected", "reason_code": "stale_lease"}, "rejected", "stale_lease"),
        ({"unexpected": "response"}, "failed", "invalid_brain_response"),
    ],
)
async def test_local_batch_stops_without_retry_or_fail_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    response: ContextUnitPayload,
    expected_status: str,
    expected_reason: str,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _Brain(attempt_response=response)

    async def fail_if_retried(_seconds: float) -> None:
        raise AssertionError("rejected or malformed attempt must not back off")

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=3,
            initial_backoff_seconds=0.001,
        ),
        brain=brain,
        sleep=fail_if_retried,
    )

    assert result.status == expected_status
    assert result.reason == expected_reason
    assert brain.attempts == 1
    assert brain.failures == []
    assert not (tmp_path / "events.jsonl").exists()


@pytest.mark.asyncio
async def test_dimension_mismatch_is_terminal_and_dlq_has_no_raw_content(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Configuration mismatch fails once rather than retrying provider work."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    assert is_terminal_error("dimension_mismatch") is True
    assert is_terminal_error("content_missing") is True

    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")
    outcome = await attempt_embedding_job(request, brain=_Brain(["retryable"], error_code="dimension_mismatch"))
    assert outcome.status == "retryable"

    fail_brain = _Brain(["retryable"], error_code="dimension_mismatch")
    result = await fail_embedding_job(request, error_code="dimension_mismatch", brain=fail_brain)
    payload = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert result == EmbeddingFailureResult(status="completed", dlq_written=True)
    assert fail_brain.failures == ["dimension_mismatch"]
    assert "embedding_generation_failed" in payload
    assert "raw secret content" not in payload
    assert "must not cross the Worker boundary" not in payload

    sweep_brain = _Brain(["retryable"], error_code="dimension_mismatch")

    async def _sleep(_seconds: float) -> None:
        raise AssertionError("terminal mismatch must not back off")

    sweep = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=2,
            initial_backoff_seconds=0.001,
        ),
        brain=sweep_brain,
        sleep=_sleep,
    )
    assert sweep.status == "completed"
    assert sweep.failed == 1
    assert sweep.dlq_events == 1
    assert sweep_brain.failures == ["dimension_mismatch"]


@pytest.mark.asyncio
async def test_local_batch_leaves_caller_owned_brain_client_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The public injected-client seam leaves its lifecycle with the caller."""
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    client = _Brain(["ready"])

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=2,
            initial_backoff_seconds=0.001,
        ),
        brain=client,
    )

    assert result.status == "completed"
    assert result.ready == 1
    assert client.claim_calls == 1
    assert client.closed is False
