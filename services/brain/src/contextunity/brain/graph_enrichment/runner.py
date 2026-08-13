"""Bounded Brain-owned execution for private document graph enrichment."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from contextunity.brain.core.config.main import GraphEnrichmentConfig
from contextunity.brain.core.exceptions import (
    BrainGraphError,
    BrainStorageError,
    BrainValidationError,
    StaleSourceRevisionError,
)
from contextunity.brain.storage.protocols.document_graph import DocumentGraphRunnerStoragePort

from ._models import (
    GraphEnrichmentClaim,
    GraphEnrichmentLease,
    GraphEnrichmentTransition,
    GraphEnrichmentTransitionState,
)
from .errors import (
    DocumentGraphAuthorityRejected,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentError,
    GraphEnrichmentExtractorRejected,
    GraphEnrichmentLeaseLost,
    GraphEnrichmentPublicationFailed,
    GraphEnrichmentRetryExhausted,
    GraphEnrichmentSnapshotRejected,
    GraphEnrichmentSourceNotCurrent,
    durable_graph_enrichment_error_code,
)
from .extractor import extract_document_graph

if TYPE_CHECKING:
    from .publication import DocumentGraphPublicationPort


class GraphEnrichmentRunner:
    """Run a bounded tenant sweep under durable lease and publication fences."""

    def __init__(
        self,
        *,
        storage: DocumentGraphRunnerStoragePort,
        publication: "DocumentGraphPublicationPort | None",
        config: GraphEnrichmentConfig,
        tenants: tuple[str, ...],
        claimant_id: str,
    ) -> None:
        self._storage = storage
        self._publication = publication
        self._config = config
        self._tenants = tuple(tenant_id for tenant_id in tenants if tenant_id)
        self._claimant_id = claimant_id

    async def run_once(self, stop: asyncio.Event | None = None) -> None:
        """Claim at most the configured global concurrency across configured tenants."""
        remaining = self._config.max_concurrency
        claims: list[GraphEnrichmentClaim] = []
        for tenant_id in self._tenants:
            if remaining == 0 or (stop is not None and stop.is_set()):
                break
            try:
                claimed = await self._storage.claim_graph_enrichment_jobs(
                    tenant_id=tenant_id,
                    limit=1,
                    claimant_id=self._claimant_id,
                    lease_ttl_seconds=self._config.lease_ttl_seconds,
                )
            except BrainStorageError:
                continue
            claims.extend(claimed)
            remaining -= len(claimed)
        if not claims or (stop is not None and stop.is_set()):
            return
        async with asyncio.TaskGroup() as claim_tasks:
            for claim in claims:
                claim_tasks.create_task(self._run_claim_contained(claim))

    async def serve(self, stop: asyncio.Event, *, interval_seconds: float = 1.0) -> None:
        """Sweep until the server-owned stop signal is set."""
        while not stop.is_set():
            async with asyncio.TaskGroup() as sweep_tasks:
                sweep = sweep_tasks.create_task(self.run_once(stop))
                stop_wait = sweep_tasks.create_task(stop.wait())
                done, _ = await asyncio.wait(
                    {sweep, stop_wait},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if sweep in done:
                    stop_wait.cancel()
                else:
                    sweep.cancel()
            if stop.is_set():
                return
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
                return
            except TimeoutError:
                continue

    async def _run_claim(self, claim: GraphEnrichmentClaim) -> None:
        if not self._config.enabled:
            await self._transition(claim.lease, state="skipped")
            return
        if self._publication is None:
            await self._transition(
                claim.lease,
                state="failed",
                error=GraphEnrichmentPublicationFailed("document graph publication is unavailable"),
            )
            return
        lease = claim.lease
        try:
            lease = await self._storage.renew_graph_enrichment_lease(
                lease=lease,
                lease_ttl_seconds=self._config.lease_ttl_seconds,
            )
            try:
                snapshot = await self._storage.read_immutable_source_revision(
                    tenant_id=lease.tenant_id,
                    source_id=lease.source_id,
                    source_revision_id=lease.source_revision_id,
                )
            except StaleSourceRevisionError as exc:
                raise GraphEnrichmentSourceNotCurrent(
                    "immutable source revision is no longer current"
                ) from exc
            except (BrainGraphError, BrainStorageError, BrainValidationError, ValueError) as exc:
                raise GraphEnrichmentSnapshotRejected(
                    "immutable source snapshot was rejected"
                ) from exc
            if snapshot.snapshot_digest() != claim.job.ref.snapshot_digest:
                await self._transition(lease, state="skipped")
                return
            batch = extract_document_graph(snapshot=snapshot, config=self._config)
            publishing = await self._transition(lease, state="publishing")
            lease = publishing.model_copy(update={"state": "publishing"})
            lease = await self._storage.renew_graph_enrichment_lease(
                lease=lease,
                lease_ttl_seconds=self._config.lease_ttl_seconds,
            )
            await self._publication.publish_fenced_in_transaction(
                snapshot=snapshot,
                batch=batch,
                lease=lease,
            )
        except GraphEnrichmentSnapshotRejected as error:
            await self._retry_or_fail(
                lease,
                attempt=claim.job.attempt,
                retry_limit=claim.job.retry_limit,
                error=error,
            )
        except GraphEnrichmentExtractorRejected as error:
            await self._retry_or_fail(
                lease,
                attempt=claim.job.attempt,
                retry_limit=claim.job.retry_limit,
                error=error,
            )
        except GraphEnrichmentBatchRejected as error:
            await self._retry_or_fail(
                lease,
                attempt=claim.job.attempt,
                retry_limit=claim.job.retry_limit,
                error=error,
            )
        except (DocumentGraphAuthorityRejected, GraphEnrichmentPublicationFailed) as error:
            await self._retry_or_fail(
                lease,
                attempt=claim.job.attempt,
                retry_limit=claim.job.retry_limit,
                error=error,
            )
        except GraphEnrichmentSourceNotCurrent:
            await self._transition(lease, state="skipped")
        except GraphEnrichmentLeaseLost:
            return
        except BrainStorageError:
            current_task = asyncio.current_task()
            if current_task is not None and current_task.cancelling():
                raise
            return

    async def _run_claim_contained(self, claim: GraphEnrichmentClaim) -> None:
        """Keep expected per-claim storage outages from terminating the tenant sweep."""
        try:
            await self._run_claim(claim)
        except BrainStorageError:
            current_task = asyncio.current_task()
            if current_task is not None and current_task.cancelling():
                raise
            return

    async def _transition(
        self,
        lease: GraphEnrichmentLease,
        *,
        state: GraphEnrichmentTransitionState,
        error: GraphEnrichmentError | None = None,
    ) -> GraphEnrichmentLease:
        transition = GraphEnrichmentTransition(
            tenant_id=lease.tenant_id,
            job_id=lease.job_id,
            expected_state=lease.state,
            claimant_id=lease.claimant_id,
            lease_epoch=lease.lease_epoch,
            state=state,
            error_code=None if error is None else durable_graph_enrichment_error_code(error),
        )
        await self._storage.transition_graph_enrichment_job(transition=transition)
        return lease

    async def _retry_or_fail(
        self,
        lease: GraphEnrichmentLease,
        *,
        attempt: int,
        retry_limit: int,
        error: GraphEnrichmentError,
    ) -> None:
        """Release a retryable lease, fencing final attempts as terminal failures."""
        try:
            if attempt >= retry_limit:
                await self._transition(
                    lease,
                    state="failed",
                    error=GraphEnrichmentRetryExhausted(
                        "graph enrichment retry limit is exhausted",
                        cause=error.code,
                    ),
                )
            else:
                await self._transition(lease, state="queued")
        except GraphEnrichmentLeaseLost:
            return


__all__ = ["GraphEnrichmentRunner"]
