"""Deterministic local ``document_graph/v1`` extraction."""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID, uuid5

from contextunity.core.cell_edges import CellEdgeReviewInput, CellRelation, UuidCellEdgeEvidenceRef
from contextunity.core.tenant_policy import canonical_cell_kind_for_tenant

from contextunity.brain.core.config.main import GraphEnrichmentConfig

from ._models import (
    GRAPH_ENRICHMENT_EXTRACTOR_ID,
    DerivedDocumentGraphBatch,
    DerivedDocumentGraphEdge,
    DerivedDocumentGraphNode,
    ImmutableSourceRevisionSnapshot,
    document_graph_batch_canonical_bytes,
)
from .errors import GraphEnrichmentBatchRejected, GraphEnrichmentExtractorRejected


def _node_key(record_key: str) -> str:
    return "r:" + sha256(record_key.encode("utf-8")).hexdigest()


def _node_id(*, source_revision_id: UUID, node_key: str) -> UUID:
    return uuid5(
        source_revision_id,
        f"{GRAPH_ENRICHMENT_EXTRACTOR_ID}:node:{node_key}",
    )


def _edge_command_id(*, source_revision_id: UUID, source_key: str, target_key: str) -> UUID:
    return uuid5(
        source_revision_id,
        f"{GRAPH_ENRICHMENT_EXTRACTOR_ID}:edge:{source_key}:{target_key}",
    )


def extract_document_graph(
    *,
    snapshot: ImmutableSourceRevisionSnapshot,
    config: GraphEnrichmentConfig,
) -> DerivedDocumentGraphBatch:
    """Transform one locked snapshot without I/O, selection, or truncation."""
    if config.extractor_id != GRAPH_ENRICHMENT_EXTRACTOR_ID:
        raise GraphEnrichmentExtractorRejected("document graph extractor identity is fixed")
    if len(snapshot.members) > config.max_nodes:
        raise GraphEnrichmentExtractorRejected(
            "snapshot exceeds the configured document graph node limit"
        )
    if len(snapshot.members) - 1 > config.max_edges:
        raise GraphEnrichmentExtractorRejected(
            "snapshot exceeds the configured document graph edge limit"
        )

    visibility = "private" if snapshot.source_visibility == "user" else "tenant"
    members_by_key = tuple(
        sorted(snapshot.members, key=lambda member: _node_key(member.record_key))
    )
    nodes = tuple(
        DerivedDocumentGraphNode(
            source_local_node_key=_node_key(member.record_key),
            cell_id=_node_id(
                source_revision_id=snapshot.source_revision_id,
                node_key=_node_key(member.record_key),
            ),
            cell_kind=canonical_cell_kind_for_tenant(snapshot.tenant_id),
            content=member.content,
            content_hash=member.content_hash,
            title=member.title,
            reference_label=member.reference_label,
            reference_locator=member.reference_locator,
            reference_anchor=member.reference_anchor,
            scope_path=member.scope_path,
            visibility=visibility,
            tenant_id=snapshot.tenant_id,
            source_id=snapshot.source_id,
            source_revision_id=snapshot.source_revision_id,
            record_key=member.record_key,
            manifest_cell_id=member.manifest_cell_id,
        )
        for member in members_by_key
    )
    adjacent = tuple(zip(snapshot.members, snapshot.members[1:]))
    edges = tuple(
        sorted(
            (
                DerivedDocumentGraphEdge(
                    command_id=_edge_command_id(
                        source_revision_id=snapshot.source_revision_id,
                        source_key=_node_key(source.record_key),
                        target_key=_node_key(target.record_key),
                    ),
                    source_local_node_key=_node_key(source.record_key),
                    target_local_node_key=_node_key(target.record_key),
                    relation=CellRelation.RELATED_TO,
                    evidence_ref=UuidCellEdgeEvidenceRef(
                        kind="brain_cell",
                        id=source.manifest_cell_id,
                    ),
                    review=CellEdgeReviewInput(review_state="not_required"),
                )
                for source, target in adjacent
            ),
            key=lambda edge: (
                edge.source_local_node_key,
                edge.target_local_node_key,
                edge.relation.value,
            ),
        )
    )
    snapshot_digest = snapshot.snapshot_digest()
    batch_bytes = len(
        document_graph_batch_canonical_bytes(
            tenant_id=snapshot.tenant_id,
            source_id=snapshot.source_id,
            source_revision_id=snapshot.source_revision_id,
            snapshot_digest=snapshot_digest,
            nodes=nodes,
            edges=edges,
        )
    )
    if batch_bytes > config.max_batch_bytes:
        raise GraphEnrichmentExtractorRejected(
            "document graph batch exceeds the configured byte limit"
        )
    return DerivedDocumentGraphBatch(
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        snapshot_digest=snapshot_digest,
        nodes=nodes,
        edges=edges,
        batch_bytes=batch_bytes,
    )


def validate_document_graph_batch(
    *,
    snapshot: ImmutableSourceRevisionSnapshot,
    batch: DerivedDocumentGraphBatch,
    config: GraphEnrichmentConfig,
) -> None:
    """Reject any batch that is not the one deterministic output for its snapshot."""
    expected = extract_document_graph(snapshot=snapshot, config=config)
    if batch != expected:
        raise GraphEnrichmentBatchRejected(
            "document graph batch is not the canonical extractor output"
        )


__all__ = ["extract_document_graph", "validate_document_graph_batch"]
