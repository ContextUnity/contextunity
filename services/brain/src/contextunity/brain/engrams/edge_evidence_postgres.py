"""PostgreSQL exact CellEdge receipt lookup for Engram evidence validation."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from contextunity.core.cell_edges import CellEdgeRevisionRef

from contextunity.brain.engrams.dependency_index import EngramEdgeDependencyReceipt
from contextunity.brain.engrams.edge_evidence_support import exact_edge_dependencies

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection


async def postgres_edge_dependencies(
    conn: PgConnection,
    *,
    tenant_id: str,
    references: Sequence[CellEdgeRevisionRef],
    lock: bool = False,
) -> tuple[EngramEdgeDependencyReceipt, ...]:
    """Return every cited current CellEdge in identity order, optionally locked for commit."""
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    if not references:
        return ()
    rows = await fetch_all_normalized(
        conn,
        """
        SELECT revision.edge_id::text AS edge_id, revision.revision_id::text AS revision_id,
               revision.content_hash, revision.source_cell_id::text AS source_cell_id,
               revision.target_cell_id::text AS target_cell_id, revision.relation, revision.evidence_refs, revision.review
        FROM cell_edges AS edge
        JOIN cell_edge_revisions AS revision
          ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id
         AND revision.revision_id = edge.current_revision_id
        WHERE edge.tenant_id = %(tenant_id)s AND edge.edge_id::text = ANY(%(edge_ids)s)
        ORDER BY edge.edge_id
        """
        + (" FOR SHARE OF edge, revision" if lock else ""),
        {"tenant_id": tenant_id, "edge_ids": [str(ref.edge_id) for ref in references]},
    )
    return exact_edge_dependencies(rows, references)


__all__ = ("postgres_edge_dependencies",)
