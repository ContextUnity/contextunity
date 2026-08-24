"""Private runner fences for document graph enrichment."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from contextunity.brain.graph_enrichment import (
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentJobRef,
    GraphEnrichmentLease,
    GraphEnrichmentTransition,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)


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
    source_id: UUID | None = None,
    source_revision_id: UUID | None = None,
    snapshot_digest: str = "a" * 64,
) -> GraphEnrichmentJob:
    job_id = uuid4()
    expires_at = datetime.now(UTC) + timedelta(minutes=1)
    return GraphEnrichmentJob.model_validate(
        {
            "ref": GraphEnrichmentJobRef(
                job_id=job_id,
                tenant_id="tenant-a",
                source_id=source_id or uuid4(),
                source_revision_id=source_revision_id or uuid4(),
                snapshot_digest=snapshot_digest,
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


class _CauseStorage(_RetryStorage):
    def __init__(
        self,
        claim: GraphEnrichmentClaim,
        *,
        snapshot: ImmutableSourceRevisionSnapshot | None = None,
        snapshot_error: BaseException | None = None,
        renew_error: BaseException | None = None,
    ) -> None:
        super().__init__(claim)
        self._snapshot = snapshot
        self._snapshot_error = snapshot_error
        self._renew_error = renew_error
        self._claimed = claim

    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob:
        self.transitions.append(transition)
        leased = transition.state == "publishing"
        return GraphEnrichmentJob.model_validate(
            {
                **self._claimed.job.model_dump(mode="json"),
                "state": transition.state,
                "claimant_id": self._claimed.lease.claimant_id if leased else None,
                "lease_expires_at": self._claimed.lease.expires_at if leased else None,
                "error_code": transition.error_code,
            }
        )

    async def renew_graph_enrichment_lease(
        self, *, lease: GraphEnrichmentLease, lease_ttl_seconds: int
    ) -> GraphEnrichmentLease:
        _ = lease_ttl_seconds
        if self._renew_error is not None:
            raise self._renew_error
        return lease

    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot:
        _ = tenant_id, source_id, source_revision_id
        if self._snapshot_error is not None:
            raise self._snapshot_error
        if self._snapshot is None:
            raise AssertionError("test fixture requires a snapshot")
        return self._snapshot


def _claim(
    *,
    expected_digest: str = "a" * 64,
    source_id: UUID | None = None,
    source_revision_id: UUID | None = None,
    attempt: int = 1,
    retry_limit: int = 3,
) -> GraphEnrichmentClaim:
    job = _job(
        source_id=source_id,
        source_revision_id=source_revision_id,
        snapshot_digest=expected_digest,
    )
    expires_at = job.lease_expires_at
    if expires_at is None:
        raise AssertionError("claimed fixture must retain its lease")
    job = GraphEnrichmentJob.model_validate(
        {
            **job.model_dump(mode="json"),
            "attempt": attempt,
            "retry_limit": retry_limit,
            "ref": {
                **job.ref.model_dump(mode="json"),
                "snapshot_digest": expected_digest,
            },
        }
    )
    return GraphEnrichmentClaim(
        job=job,
        lease=GraphEnrichmentLease(
            job_id=job.ref.job_id,
            tenant_id=job.ref.tenant_id,
            source_id=job.ref.source_id,
            source_revision_id=job.ref.source_revision_id,
            state="claimed",
            lease_epoch=job.lease_epoch,
            claimant_id="brain-test",
            expires_at=expires_at,
        ),
    )


def _snapshot(claim: GraphEnrichmentClaim) -> ImmutableSourceRevisionSnapshot:
    content = "runner source"
    return ImmutableSourceRevisionSnapshot(
        tenant_id=claim.lease.tenant_id,
        source_id=claim.lease.source_id,
        source_revision_id=claim.lease.source_revision_id,
        source_visibility="tenant",
        scope_path="documents.runner",
        manifest_digest="sha256:" + "0" * 64,
        members=(
            SnapshotMember(
                ordinal=0,
                record_key="runner:1",
                content=content,
                content_hash=sha256(content.encode()).hexdigest(),
                manifest_cell_id=uuid4(),
                scope_path="documents.runner",
                source_visibility="tenant",
            ),
        ),
    )
