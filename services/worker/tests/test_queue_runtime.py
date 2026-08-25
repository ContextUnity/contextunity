"""Behavioral checks for bounded tenant consumption."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import grpc
import pytest
from contextunity.core.exceptions import PlatformServiceError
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

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> dict[str, object]:
        return {"status": next(self.statuses), "error_code": "provider_failure"}

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> dict[str, object]:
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


class _RpcError(grpc.RpcError):
    def __init__(self, status: grpc.StatusCode) -> None:
        self._status = status

    def code(self) -> grpc.StatusCode:
        return self._status


class _FailingBrain(_Brain):
    def __init__(self, error: Exception) -> None:
        super().__init__([])
        self.error = error

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[dict[str, object]]:
        raise self.error

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> dict[str, str]:
        raise self.error

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> dict[str, str]:
        raise self.error


class _FailMutationUnavailableBrain(_Brain):
    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> dict[str, str]:
        raise _platform_error(grpc.StatusCode.UNAVAILABLE)


class _FailureResponseBrain(_Brain):
    def __init__(self, response: dict[str, object], statuses: list[str] | None = None) -> None:
        super().__init__(statuses or [])
        self.response = response

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> dict[str, object]:
        self.failures.append(error_code)
        return self.response


class _AttemptResponseBrain(_Brain):
    def __init__(self, response: dict[str, object]) -> None:
        super().__init__([])
        self.response = response
        self.attempts = 0

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> dict[str, object]:
        self.attempts += 1
        return self.response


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
    tmp_path,
    error: Exception,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    result, jobs = await claim_embedding_jobs(
        EmbeddingEnrichmentRequest(tenant_id="tenant-a"),
        brain=_FailingBrain(error),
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
    tmp_path,
    error: Exception,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    with pytest.raises(type(error), match=str(error)):
        await claim_embedding_jobs(
            EmbeddingEnrichmentRequest(tenant_id="tenant-a"),
            brain=_FailingBrain(error),
        )


@pytest.mark.asyncio
async def test_attempt_handles_transient_and_propagates_non_transient_brain_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")

    outcome = await attempt_embedding_job(
        request,
        brain=_FailingBrain(_platform_error(grpc.StatusCode.DEADLINE_EXCEEDED)),
    )
    assert outcome.status == "retryable"
    assert outcome.error_code == "brain_unavailable"

    with pytest.raises(RuntimeError, match="runtime"):
        await attempt_embedding_job(request, brain=_FailingBrain(RuntimeError("runtime")))


@pytest.mark.asyncio
async def test_fail_handles_transient_and_propagates_non_transient_brain_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")

    result = await fail_embedding_job(
        request,
        error_code="provider_failure",
        brain=_FailingBrain(_platform_error(grpc.StatusCode.UNAVAILABLE)),
    )
    assert result == EmbeddingFailureResult(status="failed", reason="brain_unavailable")

    with pytest.raises(OSError, match="os"):
        await fail_embedding_job(
            request,
            error_code="provider_failure",
            brain=_FailingBrain(OSError("os")),
        )


@pytest.mark.asyncio
async def test_fail_rejects_stale_and_malformed_brain_transitions(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    request = EmbeddingAttemptRequest(tenant_id="tenant-a", job_id="job-1", lease_id="lease-1")

    stale = await fail_embedding_job(
        request,
        error_code="provider_failure",
        brain=_FailureResponseBrain({"status": "skipped", "reason_code": "stale_lease"}),
    )
    malformed = await fail_embedding_job(
        request,
        error_code="provider_failure",
        brain=_FailureResponseBrain({"status": "ready"}),
    )

    assert stale == EmbeddingFailureResult(status="rejected", reason="stale_lease")
    assert malformed == EmbeddingFailureResult(status="failed", reason="invalid_brain_response")
    assert not (tmp_path / "events.jsonl").exists()


@pytest.mark.asyncio
async def test_fail_carries_request_validation_rejection(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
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
async def test_confirmed_failure_survives_dlq_write_failure(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import contextunity.worker.config as config
    from contextunity.worker.jobs import embedding_enrichment_runtime as runtime

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    async def fail_dlq(*args: object, **kwargs: object) -> None:
        raise OSError("dlq unavailable")

    monkeypatch.setattr(runtime, "_write_dlq", fail_dlq)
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
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=0.001,
        ),
        brain=_FailMutationUnavailableBrain(["retryable"]),
    )

    assert result.status == "failed"
    assert result.reason == "brain_unavailable"
    assert result.claimed == 1
    assert result.failed == 0
    assert result.dlq_events == 0
    assert not (tmp_path / "events.jsonl").exists()


@pytest.mark.asyncio
async def test_local_batch_stops_rejected_when_failure_lease_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=0.001,
        ),
        brain=_FailureResponseBrain(
            {"status": "skipped", "reason_code": "stale_lease"},
            statuses=["retryable"],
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
    tmp_path,
    response: dict[str, object],
    expected_status: str,
    expected_reason: str,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(config, "get_config", lambda: _config(tmp_path))
    brain = _AttemptResponseBrain(response)
    sleep = AsyncMock()

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=3,
            initial_backoff_seconds=0.001,
        ),
        brain=brain,
        sleep=sleep,
    )

    assert result.status == expected_status
    assert result.reason == expected_reason
    assert brain.attempts == 1
    assert brain.failures == []
    sleep.assert_not_awaited()
    assert not (tmp_path / "events.jsonl").exists()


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
    result = await fail_embedding_job(request, error_code="dimension_mismatch", brain=brain)
    payload = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert result == EmbeddingFailureResult(status="completed", dlq_written=True)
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
