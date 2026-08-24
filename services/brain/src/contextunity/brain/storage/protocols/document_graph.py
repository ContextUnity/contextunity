"""Private future ports for fenced document-graph publication."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable
from uuid import UUID

from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphBatch,
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentLease,
    GraphEnrichmentTransition,
    ImmutableSourceRevisionSnapshot,
)

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_contracts import (
        DocumentGraphCellEdgeAuthority,
        PreparedDocumentGraphCellEdgeCommand,
    )


@runtime_checkable
class DocumentGraphStoragePort(Protocol):
    """Own the future backend transaction enclosing a fenced publication."""

    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
        authority: "DocumentGraphCellEdgeAuthority",
        prepared_edges: "PreparedDocumentGraphCellEdgeCommand | None",
    ) -> None: ...


@runtime_checkable
class DocumentGraphRunnerStoragePort(
    Protocol,
):
    """Private storage aggregate needed by the Brain-owned runner."""

    async def claim_graph_enrichment_jobs(
        self,
        *,
        tenant_id: str,
        limit: int,
        claimant_id: str,
        lease_ttl_seconds: int,
    ) -> tuple[GraphEnrichmentClaim, ...]: ...

    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob: ...

    async def renew_graph_enrichment_lease(
        self, *, lease: GraphEnrichmentLease, lease_ttl_seconds: int
    ) -> GraphEnrichmentLease: ...

    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot: ...


__all__ = [
    "DocumentGraphRunnerStoragePort",
    "DocumentGraphStoragePort",
]
