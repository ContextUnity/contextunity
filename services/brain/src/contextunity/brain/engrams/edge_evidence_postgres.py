"""PostgreSQL exact CellEdge receipt lookup for Engram evidence validation."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from contextunity.core.cell_edges import CellEdgeRevisionRef, CellRelation

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramEdgeDependencyReceipt
from contextunity.brain.engrams.edge_evidence_support import supporting_cell_ids

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection


async def postgres_edge_dependency(
    conn: PgConnection, *, tenant_id: str, reference: CellEdgeRevisionRef, lock: bool = False
) -> tuple[EngramEdgeDependencyReceipt, tuple[UUID, ...]]:
    """Return one exact current CellEdge receipt, optionally locked for commit."""
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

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
        WHERE edge.tenant_id = %(tenant_id)s AND edge.edge_id::text = %(edge_id)s
          AND revision.revision_id::text = %(revision_id)s
          AND revision.content_hash = %(content_hash)s
        """
        + (" FOR SHARE OF edge, revision" if lock else ""),
        {
            "tenant_id": tenant_id,
            "edge_id": str(reference.edge_id),
            "revision_id": str(reference.revision_id),
            "content_hash": reference.content_hash,
        },
    )
    if len(rows) != 1:
        raise BrainValidationError("Engram CellEdge evidence is not an exact current revision")
    try:
        supporting_ids = supporting_cell_ids(rows[0].get("evidence_refs"), rows[0].get("review"))
        dependency = EngramEdgeDependencyReceipt(
            edge_id=UUID(_mapping_text(rows[0], "edge_id")),
            revision_id=UUID(_mapping_text(rows[0], "revision_id")),
            content_hash=_mapping_text(rows[0], "content_hash"),
            source_cell_id=UUID(_mapping_text(rows[0], "source_cell_id")),
            target_cell_id=UUID(_mapping_text(rows[0], "target_cell_id")),
            relation=CellRelation(_mapping_text(rows[0], "relation")),
            supporting_cell_ids=supporting_ids,
        )
        return dependency, supporting_ids
    except ValueError as exc:
        raise BrainValidationError("Engram CellEdge evidence endpoints are invalid") from exc


def _mapping_text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str):
        return value
    raise BrainValidationError(f"persisted Engram {field} is invalid")


__all__ = ("postgres_edge_dependency",)
