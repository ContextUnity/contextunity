"""Private composition seam for atomic revision-bound graph publication."""

from __future__ import annotations

from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
)

from contextunity.brain._cell_edge_contracts import DocumentGraphCellEdgeAuthority
from contextunity.brain.cell_edges import CellEdgeUseCase
from contextunity.brain.core.config.main import GraphEnrichmentConfig
from contextunity.brain.storage.protocols.document_graph import DocumentGraphStoragePort

from ._models import (
    DerivedDocumentGraphBatch,
    GraphEnrichmentLease,
    ImmutableSourceRevisionSnapshot,
    has_concrete_graph_source_owner,
    has_concrete_graph_tenant,
)
from .errors import (
    DocumentGraphAuthorityRejected,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentDisabled,
    GraphEnrichmentPublicationFailed,
)
from .extractor import validate_document_graph_batch


class DocumentGraphCellEdgeAuthorityResolver:
    """Derive the sole graph-writer authority from one locked source snapshot."""

    @staticmethod
    def resolve(*, snapshot: ImmutableSourceRevisionSnapshot) -> DocumentGraphCellEdgeAuthority:
        owner = snapshot.source_owner_user_id
        if owner is None or not has_concrete_graph_source_owner(owner):
            raise DocumentGraphAuthorityRejected("document graph source has no concrete owner")
        if not has_concrete_graph_tenant(snapshot.tenant_id):
            raise DocumentGraphAuthorityRejected("document graph source authority is not concrete")
        return DocumentGraphCellEdgeAuthority(
            tenant_id=snapshot.tenant_id,
            principal_id=(
                f"document-graph-source-owner:{snapshot.source_id}:{snapshot.source_revision_id}"
            ),
            user_id=owner,
            source_id=snapshot.source_id,
            source_revision_id=snapshot.source_revision_id,
            source_scope_path=snapshot.scope_path,
            source_visibility=snapshot.source_visibility,
            cell_visibility=("private" if snapshot.source_visibility == "user" else "tenant"),
            snapshot_digest=snapshot.snapshot_digest(),
        )


class DocumentGraphPublicationPort:
    """Composition-only adapter that preserves locked source authority at commit."""

    def __init__(
        self,
        *,
        storage: DocumentGraphStoragePort,
        cell_edges: CellEdgeUseCase | None,
        config: GraphEnrichmentConfig,
    ) -> None:
        self._storage = storage
        self._cell_edges = cell_edges
        self._config = config

    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
    ) -> GraphEnrichmentDisabled | None:
        if not self._config.enabled:
            return GraphEnrichmentDisabled()
        validate_document_graph_batch(snapshot=snapshot, batch=batch, config=self._config)
        self._validate_batch(snapshot=snapshot, batch=batch, lease=lease)
        authority = DocumentGraphCellEdgeAuthorityResolver.resolve(snapshot=snapshot)
        prepared_edges = None
        if batch.edges and self._cell_edges is None:
            raise GraphEnrichmentPublicationFailed(
                "document graph publication has no CellEdge authority"
            )
        if self._cell_edges is not None and batch.edges:
            prepared_edges = self._cell_edges.prepare_document_graph_create(
                authority=authority,
                request=document_graph_edge_request(batch=batch),
            )
        await self._storage.publish_fenced_in_transaction(
            snapshot=snapshot,
            batch=batch,
            lease=lease,
            authority=authority,
            prepared_edges=prepared_edges,
        )
        return None

    @staticmethod
    def _validate_batch(
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
    ) -> None:
        if (
            batch.tenant_id != snapshot.tenant_id
            or batch.source_id != snapshot.source_id
            or batch.source_revision_id != snapshot.source_revision_id
            or batch.snapshot_digest != snapshot.snapshot_digest()
            or lease.tenant_id != snapshot.tenant_id
            or lease.source_id != snapshot.source_id
            or lease.source_revision_id != snapshot.source_revision_id
        ):
            raise GraphEnrichmentBatchRejected(
                "document graph publication does not match its locked source"
            )
        expected_visibility = "private" if snapshot.source_visibility == "user" else "tenant"
        if any(
            node.tenant_id != snapshot.tenant_id
            or node.source_id != snapshot.source_id
            or node.source_revision_id != snapshot.source_revision_id
            or node.visibility != expected_visibility
            or node.scope_path != snapshot.scope_path
            for node in batch.nodes
        ):
            raise DocumentGraphAuthorityRejected(
                "derived graph nodes widen locked source authority"
            )
        manifest_ids = {member.manifest_cell_id for member in snapshot.members}
        if any(edge.evidence_ref.id not in manifest_ids for edge in batch.edges):
            raise DocumentGraphAuthorityRejected(
                "derived graph edge evidence is outside the locked manifest"
            )


def document_graph_edge_request(*, batch: DerivedDocumentGraphBatch) -> CreateCellEdgesInput:
    """Project only canonical deterministic derived edges into the CellEdge command form."""
    nodes = {node.source_local_node_key: node for node in batch.nodes}
    return CreateCellEdgesInput(
        tenant_id=batch.tenant_id,
        mutations=tuple(
            CreateCellEdgeMutation(
                command_id=edge.command_id,
                source_cell_id=nodes[edge.source_local_node_key].cell_id,
                target_cell_id=nodes[edge.target_local_node_key].cell_id,
                relation=edge.relation,
                weight=edge.weight,
                evidence_refs=(edge.evidence_ref,),
                review=CellEdgeReviewInput(review_state="not_required"),
            )
            for edge in batch.edges
        ),
    )


__all__ = [
    "DocumentGraphCellEdgeAuthorityResolver",
    "DocumentGraphPublicationPort",
    "document_graph_edge_request",
]
