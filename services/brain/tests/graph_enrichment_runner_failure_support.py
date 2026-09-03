"""Private runner fences for document graph enrichment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.graph_enrichment import (
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentJobRef,
    GraphEnrichmentLease,
    GraphEnrichmentTransition,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)


@dataclass(frozen=True)
class GraphEnrichmentClaimRequest:
    """Observed runner claim boundary inputs."""

    tenant_id: str
    limit: int
    claimant_id: str
    lease_ttl_seconds: int


@dataclass(frozen=True)
class FakeClock:
    """Deterministic clock for lease-renewal fixtures."""

    current: datetime = datetime(2026, 1, 1, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current


class ScriptedGraphRunnerStorage:
    """Typed runner storage script with transition receipts."""

    def __init__(
        self,
        claim: GraphEnrichmentClaim,
        *,
        snapshot: ImmutableSourceRevisionSnapshot | None = None,
        snapshot_error: BaseException | None = None,
        renew_error: BrainStorageError | None = None,
        publication_lease: GraphEnrichmentLease | None = None,
        expected_tenant_ids: tuple[str, ...] = ("tenant-a",),
        expected_claimant_id: str = "brain-test",
        expected_limit: int = 1,
        expected_lease_ttl_seconds: int = 300,
        clock: FakeClock | None = None,
    ) -> None:
        self._claim: GraphEnrichmentClaim | None = claim
        self._claimed = claim
        self._active_lease = claim.lease
        self._snapshot = snapshot
        self._snapshot_error = snapshot_error
        self._renew_error = renew_error
        self._publication_lease = publication_lease
        self._expected_tenant_ids = expected_tenant_ids
        self._expected_claimant_id = expected_claimant_id
        self._expected_limit = expected_limit
        self._expected_lease_ttl_seconds = expected_lease_ttl_seconds
        self._clock = clock or FakeClock()
        self._renewals = 0
        self.transitions: list[GraphEnrichmentTransition] = []
        self.transition_leases: list[GraphEnrichmentLease] = []
        self.renewed_leases: list[GraphEnrichmentLease] = []
        self.claim_requests: list[GraphEnrichmentClaimRequest] = []
        self.snapshot_reads = 0

    async def claim_graph_enrichment_jobs(
        self,
        *,
        tenant_id: str,
        limit: int,
        claimant_id: str,
        lease_ttl_seconds: int,
    ) -> tuple[GraphEnrichmentClaim, ...]:
        request = GraphEnrichmentClaimRequest(
            tenant_id=tenant_id,
            limit=limit,
            claimant_id=claimant_id,
            lease_ttl_seconds=lease_ttl_seconds,
        )
        self.claim_requests.append(request)
        if (
            tenant_id not in self._expected_tenant_ids
            or limit != self._expected_limit
            or claimant_id != self._expected_claimant_id
            or lease_ttl_seconds != self._expected_lease_ttl_seconds
        ):
            raise AssertionError(f"unexpected graph enrichment claim request: {request}")
        claim, self._claim = self._claim, None
        return () if claim is None else (claim,)

    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob:
        lease = self._active_lease
        if (
            transition.tenant_id != lease.tenant_id
            or transition.job_id != lease.job_id
            or transition.expected_state != lease.state
            or transition.claimant_id != lease.claimant_id
            or transition.lease_epoch != lease.lease_epoch
        ):
            raise AssertionError(f"unexpected graph enrichment transition: {transition}")
        self.transitions.append(transition)
        self.transition_leases.append(lease)
        leased = transition.state == "publishing"
        self._active_lease = lease.model_copy(update={"state": transition.state})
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
        expected = self._active_lease
        if (
            lease.tenant_id != expected.tenant_id
            or lease.source_id != expected.source_id
            or lease.source_revision_id != expected.source_revision_id
            or lease.job_id != expected.job_id
            or lease.state != expected.state
            or lease.claimant_id != expected.claimant_id
            or lease.lease_epoch != expected.lease_epoch
            or lease_ttl_seconds != self._expected_lease_ttl_seconds
        ):
            raise AssertionError(f"unexpected graph enrichment lease renewal: {lease}")
        self._renewals += 1
        if self._renew_error is not None:
            raise self._renew_error
        renewed_lease = lease.model_copy(
            update={"expires_at": self._clock.now() + timedelta(seconds=lease_ttl_seconds)}
        )
        if self._renewals == 2 and self._publication_lease is not None:
            renewed_lease = self._publication_lease.model_copy(
                update={"expires_at": renewed_lease.expires_at}
            )
        self._active_lease = renewed_lease
        self.renewed_leases.append(renewed_lease)
        return renewed_lease

    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot:
        lease = self._active_lease
        if (
            tenant_id != lease.tenant_id
            or source_id != lease.source_id
            or source_revision_id != lease.source_revision_id
        ):
            raise AssertionError("unexpected graph enrichment source revision read")
        self.snapshot_reads += 1
        if self._snapshot_error is not None:
            raise self._snapshot_error
        if self._snapshot is None:
            raise AssertionError("test fixture requires a snapshot")
        return self._snapshot


def job(
    *,
    state: str = "claimed",
    source_id: UUID | None = None,
    source_revision_id: UUID | None = None,
    snapshot_digest: str = "a" * 64,
) -> GraphEnrichmentJob:
    job_id = uuid4()
    expires_at = FakeClock().now() + timedelta(minutes=1)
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


def claim(
    *,
    expected_digest: str = "a" * 64,
    source_id: UUID | None = None,
    source_revision_id: UUID | None = None,
    attempt: int = 1,
    retry_limit: int = 3,
) -> GraphEnrichmentClaim:
    graph_job = job(
        source_id=source_id,
        source_revision_id=source_revision_id,
        snapshot_digest=expected_digest,
    )
    expires_at = graph_job.lease_expires_at
    if expires_at is None:
        raise AssertionError("claimed fixture must retain its lease")
    claimed_job = GraphEnrichmentJob.model_validate(
        {
            **graph_job.model_dump(mode="json"),
            "attempt": attempt,
            "retry_limit": retry_limit,
            "ref": {
                **graph_job.ref.model_dump(mode="json"),
                "snapshot_digest": expected_digest,
            },
        }
    )
    return GraphEnrichmentClaim(
        job=claimed_job,
        lease=GraphEnrichmentLease(
            job_id=graph_job.ref.job_id,
            tenant_id=graph_job.ref.tenant_id,
            source_id=graph_job.ref.source_id,
            source_revision_id=graph_job.ref.source_revision_id,
            state="claimed",
            lease_epoch=graph_job.lease_epoch,
            claimant_id="brain-test",
            expires_at=expires_at,
        ),
    )


def snapshot(
    claim: GraphEnrichmentClaim, *, owner: str | None = "graph-owner"
) -> ImmutableSourceRevisionSnapshot:
    content = "runner source"
    return ImmutableSourceRevisionSnapshot(
        tenant_id=claim.lease.tenant_id,
        source_id=claim.lease.source_id,
        source_revision_id=claim.lease.source_revision_id,
        source_owner_user_id=owner,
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


def mismatched_publication_lease(claim: GraphEnrichmentClaim) -> GraphEnrichmentLease:
    return claim.lease.model_copy(update={"source_revision_id": uuid4()})


def claim_for_snapshot(
    source_snapshot: ImmutableSourceRevisionSnapshot,
    *,
    attempt: int = 1,
    retry_limit: int = 3,
) -> GraphEnrichmentClaim:
    return claim(
        expected_digest=source_snapshot.snapshot_digest(),
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        attempt=attempt,
        retry_limit=retry_limit,
    )
