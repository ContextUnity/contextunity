"""Private persistence port for revision-bound graph-enrichment jobs."""

from __future__ import annotations

from typing import Protocol

from contextunity.brain.graph_enrichment import (
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentJobRef,
    GraphEnrichmentLease,
    GraphEnrichmentRequest,
    GraphEnrichmentTransition,
)


class GraphEnrichmentStorageProtocol(Protocol):
    """Durable semantic enqueue and fenced job lifecycle without publication."""

    async def enqueue_graph_enrichment(
        self,
        *,
        request: GraphEnrichmentRequest,
        retry_limit: int,
    ) -> GraphEnrichmentJobRef: ...

    async def claim_graph_enrichment_jobs(
        self,
        *,
        tenant_id: str,
        limit: int,
        claimant_id: str,
        lease_ttl_seconds: int,
    ) -> tuple[GraphEnrichmentClaim, ...]: ...

    async def transition_graph_enrichment_job(
        self,
        *,
        transition: GraphEnrichmentTransition,
    ) -> GraphEnrichmentJob: ...

    async def renew_graph_enrichment_lease(
        self,
        *,
        lease: GraphEnrichmentLease,
        lease_ttl_seconds: int,
    ) -> GraphEnrichmentLease: ...


__all__ = ["GraphEnrichmentStorageProtocol"]
