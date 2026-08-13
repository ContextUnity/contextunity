"""SQLite derived document-graph Cell persistence."""

from __future__ import annotations

import json
import sqlite3

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphNode,
    ImmutableSourceRevisionSnapshot,
)

from ._source_lifecycle_common import SourceLifecycleCommonMixin


def insert_derived_document_graph_cells_in_transaction(
    *,
    transaction: sqlite3.Connection,
    snapshot: ImmutableSourceRevisionSnapshot,
    nodes: tuple[DerivedDocumentGraphNode, ...],
) -> None:
    """Persist graph-owned Cells without changing the locked source manifest."""
    for node in nodes:
        if (
            node.tenant_id != snapshot.tenant_id
            or node.source_id != snapshot.source_id
            or node.source_revision_id != snapshot.source_revision_id
            or node.scope_path != snapshot.scope_path
        ):
            raise BrainValidationError("derived Cell does not match its locked source")
        transaction.execute(
            "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, "
            "source_revision_id, source_record_key, source_ref, title, content, struct_data, "
            "scope_path, content_hash, confidence, visibility, updated_at) VALUES (?, ?, ?, ?, "
            "'document_graph', ?, ?, ?, ?, ?, ?, ?, ?, ?, 1.0, ?, datetime('now'))",
            (
                str(node.cell_id),
                node.tenant_id,
                snapshot.source_owner_user_id,
                node.cell_kind,
                str(node.source_id),
                str(node.source_revision_id),
                node.record_key,
                str(snapshot.source_revision_id),
                node.title,
                node.content,
                json.dumps(
                    {
                        "source_id": str(node.source_id),
                        "source_revision_id": str(node.source_revision_id),
                        "source_record_key": node.record_key,
                        "source_local_node_key": node.source_local_node_key,
                        "manifest_cell_id": str(node.manifest_cell_id),
                        "title": node.title,
                        "reference_label": node.reference_label,
                        "reference_locator": node.reference_locator,
                        "reference_anchor": node.reference_anchor,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                node.scope_path,
                node.content_hash,
                node.visibility,
            ),
        )


class SourceLifecycleGraphCellsMixin(SourceLifecycleCommonMixin):
    """Expose transaction validation through the storage protocol."""

    async def insert_derived_document_graph_cells_in_transaction(
        self,
        *,
        transaction: object,
        snapshot: ImmutableSourceRevisionSnapshot,
        nodes: tuple[DerivedDocumentGraphNode, ...],
    ) -> None:
        if not isinstance(transaction, sqlite3.Connection):
            raise BrainValidationError("document graph transaction is not a SQLite connection")
        insert_derived_document_graph_cells_in_transaction(
            transaction=transaction, snapshot=snapshot, nodes=nodes
        )
