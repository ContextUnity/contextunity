"""Private document-graph publication authority tests."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)

from contextunity.brain._cell_edge_contracts import (
    DocumentGraphCellEdgeAuthority,
    PreparedDocumentGraphCellEdgeCommand,
)
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphBatch,
    GraphEnrichmentLease,
    GraphEnrichmentPublicationFailed,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)
from contextunity.brain.storage.protocols.document_graph import DocumentGraphStoragePort


def snapshot(
    *, visibility: Literal["user", "tenant"], owner: str | None
) -> ImmutableSourceRevisionSnapshot:
    content = "locked source"
    return ImmutableSourceRevisionSnapshot(
        tenant_id="tenant-a",
        source_id=uuid4(),
        source_revision_id=uuid4(),
        source_owner_user_id=owner,
        source_visibility=visibility,
        scope_path="documents.private",
        manifest_digest="sha256:" + "0" * 64,
        members=(
            SnapshotMember(
                ordinal=0,
                record_key="document:1",
                content=content,
                content_hash=sha256(content.encode()).hexdigest(),
                manifest_cell_id=uuid4(),
                scope_path="documents.private",
                source_visibility=visibility,
            ),
        ),
    )


def graph_source_command() -> CellSourceCommand:
    """Build one eligible durable source for SQLite graph-job fixtures."""
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="tenant-a", user_id="graph-owner"),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key="document-graph-publication",
            source_uri="source://document-graph-publication",
            kind="knowledge",
        ),
        scope_path="documents.private",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="document:1",
                search_text="locked source",
                title="document-graph-publication.txt",
                payload={"filename": "document-graph-publication.txt"},
            ),
        ),
    )


@dataclass(frozen=True)
class PublicationCall:
    """Typed storage boundary receipt for composition assertions."""

    snapshot: ImmutableSourceRevisionSnapshot
    batch: DerivedDocumentGraphBatch
    lease: GraphEnrichmentLease
    authority: DocumentGraphCellEdgeAuthority
    prepared_edges: PreparedDocumentGraphCellEdgeCommand | None


class NoWriteStorage(DocumentGraphStoragePort):
    def __init__(self) -> None:
        self.calls = 0

    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
        authority: DocumentGraphCellEdgeAuthority,
        prepared_edges: PreparedDocumentGraphCellEdgeCommand | None,
    ) -> None:
        _ = snapshot, batch, lease, authority, prepared_edges
        self.calls += 1


class RecordingStorage(NoWriteStorage):
    def __init__(self, *, failure: GraphEnrichmentPublicationFailed | None = None) -> None:
        super().__init__()
        self.call: PublicationCall | None = None
        self._failure = failure

    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
        authority: DocumentGraphCellEdgeAuthority,
        prepared_edges: PreparedDocumentGraphCellEdgeCommand | None,
    ) -> None:
        self.calls += 1
        self.call = PublicationCall(
            snapshot=snapshot,
            batch=batch,
            lease=lease,
            authority=authority,
            prepared_edges=prepared_edges,
        )
        if self._failure is not None:
            raise self._failure
