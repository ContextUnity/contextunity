"""Private reader and runner fences for document graph enrichment."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.graph_enrichment import (
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentJobRef,
    GraphEnrichmentLease,
    GraphEnrichmentTransition,
    GraphUnavailable,
    ImmutableSourceRevisionSnapshot,
)
from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort
from contextunity.brain.graph_enrichment.reader import CurrentDocumentGraphReader
from contextunity.brain.graph_enrichment.runner import GraphEnrichmentRunner


class _UnavailableReaderStorage:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> GraphUnavailable:
        self.calls.append((tenant_id, user_id, source_id))
        return GraphUnavailable()


class _FailingReaderStorage:
    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> GraphUnavailable:
        _ = tenant_id, user_id, source_id
        raise RuntimeError("private backend is unavailable")


class _CancelledReaderStorage:
    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> GraphUnavailable:
        _ = tenant_id, user_id, source_id
        raise asyncio.CancelledError()


class _RetryStorage:
    def __init__(self, claim: GraphEnrichmentClaim) -> None:
        self._claim: GraphEnrichmentClaim | None = claim
        self.transitions: list[GraphEnrichmentTransition] = []

    async def claim_graph_enrichment_jobs(
        self,
        *,
        tenant_id: str,
        limit: int,
        claimant_id: str,
        lease_ttl_seconds: int,
    ) -> tuple[GraphEnrichmentClaim, ...]:
        _ = tenant_id, limit, claimant_id, lease_ttl_seconds
        claim, self._claim = self._claim, None
        return () if claim is None else (claim,)

    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob:
        self.transitions.append(transition)
        return GraphEnrichmentJob.model_validate(
            {
                **_job().model_dump(mode="json"),
                "state": transition.state,
                "claimant_id": None,
                "lease_expires_at": None,
                "error_code": transition.error_code,
            }
        )

    async def renew_graph_enrichment_lease(
        self, *, lease: GraphEnrichmentLease, lease_ttl_seconds: int
    ) -> GraphEnrichmentLease:
        _ = lease_ttl_seconds
        return lease

    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot:
        _ = tenant_id, source_id, source_revision_id
        raise ValueError("retryable snapshot failure")


class _RetryPublicationStorage:
    async def publish_fenced_in_transaction(self, **_kwargs: object) -> None:
        raise AssertionError("snapshot failure must prevent publication")


class _DisabledRunnerStorage:
    def __init__(self, claim: GraphEnrichmentClaim) -> None:
        self._claim: GraphEnrichmentClaim | None = claim
        self.transitions: list[GraphEnrichmentTransition] = []
        self.snapshot_reads = 0

    async def claim_graph_enrichment_jobs(
        self,
        *,
        tenant_id: str,
        limit: int,
        claimant_id: str,
        lease_ttl_seconds: int,
    ) -> tuple[GraphEnrichmentClaim, ...]:
        _ = tenant_id, limit, claimant_id, lease_ttl_seconds
        claim, self._claim = self._claim, None
        return () if claim is None else (claim,)

    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob:
        self.transitions.append(transition)
        return _job(state=transition.state)

    async def renew_graph_enrichment_lease(
        self, *, lease: GraphEnrichmentLease, lease_ttl_seconds: int
    ) -> GraphEnrichmentLease:
        _ = lease, lease_ttl_seconds
        raise AssertionError("disabled runner must not renew a lease")

    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot:
        _ = tenant_id, source_id, source_revision_id
        self.snapshot_reads += 1
        raise AssertionError("disabled runner must not extract")


def _job(
    *,
    state: str = "claimed",
) -> GraphEnrichmentJob:
    job_id = uuid4()
    expires_at = datetime.now(UTC) + timedelta(minutes=1)
    return GraphEnrichmentJob.model_validate(
        {
            "ref": GraphEnrichmentJobRef(
                job_id=job_id,
                tenant_id="tenant-a",
                source_id=uuid4(),
                source_revision_id=uuid4(),
                snapshot_digest="a" * 64,
                semantic_digest="b" * 64,
            ),
            "operation_id": uuid4(),
            "state": state,
            "retry_limit": 3,
            "attempt": 1,
            "lease_epoch": 1,
            "claimant_id": "brain-test" if state in {"claimed", "publishing"} else None,
            "lease_expires_at": expires_at if state in {"claimed", "publishing"} else None,
        }
    )


@pytest.mark.asyncio
async def test_reader_rejects_empty_private_subject_without_storage_access() -> None:
    storage = _UnavailableReaderStorage()
    reader = CurrentDocumentGraphReader(storage)

    result = await reader.read(tenant_id="tenant-a", user_id="", source_id="source-a")

    assert result == GraphUnavailable()
    assert storage.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id", ("*", "system", "system:brain", " user-a "))
async def test_reader_rejects_non_concrete_private_subject_without_storage_access(
    user_id: str,
) -> None:
    storage = _UnavailableReaderStorage()

    result = await CurrentDocumentGraphReader(storage).read(
        tenant_id="tenant-a",
        user_id=user_id,
        source_id="source-a",
    )

    assert result == GraphUnavailable()
    assert storage.calls == []


@pytest.mark.asyncio
async def test_reader_converts_backend_failure_to_unavailable() -> None:
    result = await CurrentDocumentGraphReader(_FailingReaderStorage()).read(
        tenant_id="tenant-a",
        user_id="user-a",
        source_id="source-a",
    )

    assert result == GraphUnavailable()


@pytest.mark.asyncio
async def test_reader_does_not_convert_cancellation() -> None:
    with pytest.raises(asyncio.CancelledError):
        await CurrentDocumentGraphReader(_CancelledReaderStorage()).read(
            tenant_id="tenant-a",
            user_id="user-a",
            source_id="source-a",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("retry_limit", "attempt", "expected_state"),
    [(0, 0, "failed"), (1, 0, "queued"), (1, 1, "failed"), (3, 2, "queued"), (3, 3, "failed")],
)
async def test_runner_requeues_only_below_retry_limit(
    retry_limit: int,
    attempt: int,
    expected_state: str,
) -> None:
    job = _job()
    if job.lease_expires_at is None:
        raise AssertionError("claimed fixture must retain its lease")
    lease = GraphEnrichmentLease(
        job_id=job.ref.job_id,
        tenant_id=job.ref.tenant_id,
        source_id=job.ref.source_id,
        source_revision_id=job.ref.source_revision_id,
        state="claimed",
        lease_epoch=job.lease_epoch,
        claimant_id="brain-test",
        expires_at=job.lease_expires_at,
    )
    job = GraphEnrichmentJob.model_validate(
        {
            **job.model_dump(mode="json"),
            "retry_limit": retry_limit,
            "attempt": attempt,
        }
    )
    claim = GraphEnrichmentClaim(job=job, lease=lease)
    storage = _RetryStorage(claim)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=DocumentGraphPublicationPort(
            storage=_RetryPublicationStorage(),
            cell_edges=None,
            config=GraphEnrichmentConfig(enabled=True, retry_limit=retry_limit),
        ),
        config=GraphEnrichmentConfig(enabled=True, retry_limit=retry_limit),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert [transition.state for transition in storage.transitions] == [expected_state]


@pytest.mark.asyncio
async def test_disabled_runner_fences_claim_skipped_without_extraction() -> None:
    job = _job()
    if job.lease_expires_at is None:
        raise AssertionError("claimed fixture must retain its lease")
    claim = GraphEnrichmentClaim(
        job=job,
        lease=GraphEnrichmentLease(
            job_id=job.ref.job_id,
            tenant_id=job.ref.tenant_id,
            source_id=job.ref.source_id,
            source_revision_id=job.ref.source_revision_id,
            state="claimed",
            lease_epoch=job.lease_epoch,
            claimant_id="brain-test",
            expires_at=job.lease_expires_at,
        ),
    )
    storage = _DisabledRunnerStorage(claim)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=None,
        config=GraphEnrichmentConfig(enabled=False),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert storage.snapshot_reads == 0
    assert [transition.state for transition in storage.transitions] == ["skipped"]
