"""Private future ports for fenced document-graph publication and reads."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable
from uuid import UUID

from contextunity.brain.core.config.main import GraphEnrichmentConfig
from contextunity.brain.graph_enrichment import (
    CurrentDerivedDocumentGraph,
    DerivedDocumentGraphBatch,
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentLease,
    GraphEnrichmentTransition,
    GraphUnavailable,
    ImmutableSourceRevisionSnapshot,
)

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_use_case import CellEdgeUseCase


@runtime_checkable
class DocumentGraphStoragePort(Protocol):
    """Own the future backend transaction enclosing a fenced publication."""

    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
        cell_edges: CellEdgeUseCase,
        config: GraphEnrichmentConfig,
    ) -> None: ...


class DocumentGraphReaderStoragePort(Protocol):
    """Return only an authorized current private graph or unavailable."""

    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> CurrentDerivedDocumentGraph | GraphUnavailable: ...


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
    "DocumentGraphReaderStoragePort",
    "DocumentGraphRunnerStoragePort",
    "DocumentGraphStoragePort",
]
