"""Backend-parity resolution of current immutable CellEdge Engram evidence."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from contextunity.core.cell_edges import CellEdgeRevisionRef
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEvidenceRef,
)
from contextunity.core.parsing import json_dumps
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramEdgeDependencyReceipt,
    EngramResolvedDependencies,
)
from contextunity.brain.engrams.edge_evidence_postgres import postgres_edge_dependencies
from contextunity.brain.engrams.edge_evidence_receipts import (
    EngramVerifiedSubject,
    dependency_receipt_from_row,
    postgres_owner_receipts,
    provenance_receipt,
    sqlite_owner_receipts,
)
from contextunity.brain.engrams.edge_evidence_support import exact_edge_dependencies, row_text

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection


_CELL_NOT_CURRENT = "Engram Cell dependency is not current through its source manifest"


def _cited_edges(evidence_refs: tuple[EngramEvidenceRef, ...]) -> tuple[CellEdgeRevisionRef, ...]:
    return tuple(ref for ref in evidence_refs if isinstance(ref, CellEdgeRevisionRef))


def _cell_closure(
    linked_cell_ids: tuple[UUID, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...],
    edges: tuple[EngramEdgeDependencyReceipt, ...],
) -> tuple[set[UUID], set[UUID]]:
    """Return the Cells provenance records and the wider set that must be current."""
    cited = {*linked_cell_ids, *(ref.id for ref in evidence_refs if ref.kind == "brain_cell")}
    endpoints = {cell for edge in edges for cell in (edge.source_cell_id, edge.target_cell_id)}
    return cited | endpoints, cited.union(*(edge.cell_ids for edge in edges))


def _current_cells(
    rows: Sequence[Mapping[str, object]], *, cell_ids: set[UUID], subject: EngramVerifiedSubject
) -> tuple[EngramDependencyReceipt, ...]:
    """Decode one current row per required Cell, rejecting any missing Cell."""
    if len(rows) != len(cell_ids):
        raise BrainValidationError(_CELL_NOT_CURRENT)
    return tuple(dependency_receipt_from_row(row, subject=subject) for row in rows)


def sqlite_dependencies(
    db: sqlite3.Connection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    linked_cell_ids: tuple[UUID, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...],
    target_scope: SearchScope = SearchScope(mode="tenant"),
) -> EngramResolvedDependencies:
    """Resolve current evidence with one CellEdge read and one Cell read."""
    subject.assert_tenant_owner(tenant_id=tenant_id, user_id=user_id)
    edges = _sqlite_edge_dependencies(
        db, tenant_id=tenant_id, references=_cited_edges(evidence_refs)
    )
    provenance_ids, current_ids = _cell_closure(linked_cell_ids, evidence_refs, edges)
    dependencies = _sqlite_cells(db, tenant_id=tenant_id, subject=subject, cell_ids=current_ids)
    return EngramResolvedDependencies(
        provenance=provenance_receipt(
            tuple(item for item in dependencies if item.cell_id in provenance_ids),
            evidence_refs,
            sqlite_owner_receipts(
                db,
                subject=subject,
                tenant_id=tenant_id,
                user_id=user_id,
                target_scope=target_scope,
                evidence_refs=evidence_refs,
            ),
        ),
        edge_dependencies=edges,
        current_dependencies=dependencies,
    )


def _sqlite_edge_dependencies(
    db: sqlite3.Connection, *, tenant_id: str, references: tuple[CellEdgeRevisionRef, ...]
) -> tuple[EngramEdgeDependencyReceipt, ...]:
    if not references:
        return ()
    rows = db.execute(
        """
        SELECT revision.edge_id, revision.revision_id, revision.content_hash,
               revision.source_cell_id, revision.target_cell_id, revision.relation, revision.evidence_refs, revision.review
        FROM cell_edges AS edge
        JOIN cell_edge_revisions AS revision
          ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id
         AND revision.revision_id = edge.current_revision_id
        WHERE edge.tenant_id = ? AND edge.edge_id IN (SELECT value FROM json_each(?))
        ORDER BY edge.edge_id
        """,
        (tenant_id, json_dumps([str(ref.edge_id) for ref in references])),
    ).fetchall()
    return exact_edge_dependencies([dict(row) for row in rows], references)


def _sqlite_cells(
    db: sqlite3.Connection, *, tenant_id: str, subject: EngramVerifiedSubject, cell_ids: set[UUID]
) -> tuple[EngramDependencyReceipt, ...]:
    if not cell_ids:
        return ()
    rows = db.execute(
        """
        SELECT cell.id AS cell_id, cell.content_hash, cell.scope_path, cell.source_type, cell.visibility,
               cell.user_id AS cell_owner_user_id, source.source_id,
               source.current_revision_id AS source_revision_id,
               source.user_id AS source_owner_user_id, source.visibility AS source_visibility,
               source.redaction_status, revision.manifest_hash
        FROM cells AS cell
        JOIN cell_sources AS source
          ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
        JOIN cell_source_revisions AS revision
          ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
         AND revision.revision_id = source.current_revision_id
        JOIN cell_source_revision_cells AS manifest
          ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
         AND manifest.revision_id = source.current_revision_id AND manifest.cell_id = cell.id
         AND manifest.record_key = cell.source_record_key AND manifest.content_hash = cell.content_hash
        WHERE cell.tenant_id = ? AND cell.id IN (SELECT value FROM json_each(?))
          AND source.state = 'active' AND cell.source_revision_id = source.current_revision_id
        ORDER BY cell.id
        """,
        (tenant_id, json_dumps(sorted(map(str, cell_ids)))),
    ).fetchall()
    return _current_cells([dict(row) for row in rows], cell_ids=cell_ids, subject=subject)


async def postgres_dependencies(
    conn: PgConnection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    linked_cell_ids: tuple[UUID, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...],
    target_scope: SearchScope = SearchScope(mode="tenant"),
    lock: bool = True,
) -> EngramResolvedDependencies:
    """Resolve current evidence set-wise, locking it unless one snapshot already fences the read."""
    subject.assert_tenant_owner(tenant_id=tenant_id, user_id=user_id)
    references = _cited_edges(evidence_refs)
    edges = await postgres_edge_dependencies(conn, tenant_id=tenant_id, references=references)
    provenance_ids, current_ids = _cell_closure(linked_cell_ids, evidence_refs, edges)
    if lock:
        await _lock_postgres_sources(conn, tenant_id=tenant_id, cell_ids=current_ids)
    dependencies = await _postgres_cells(
        conn, tenant_id=tenant_id, subject=subject, cell_ids=current_ids, lock=lock
    )
    if lock and edges != await postgres_edge_dependencies(
        conn, tenant_id=tenant_id, references=references, lock=True
    ):
        raise BrainValidationError("Engram CellEdge evidence changed before its head was locked")
    return EngramResolvedDependencies(
        provenance=provenance_receipt(
            tuple(item for item in dependencies if item.cell_id in provenance_ids),
            evidence_refs,
            await postgres_owner_receipts(
                conn,
                subject=subject,
                tenant_id=tenant_id,
                user_id=user_id,
                target_scope=target_scope,
                evidence_refs=evidence_refs,
                lock=lock,
            ),
        ),
        edge_dependencies=edges,
        current_dependencies=dependencies,
    )


async def _lock_postgres_sources(
    conn: PgConnection, *, tenant_id: str, cell_ids: set[UUID]
) -> None:
    """Lock every Cell's source in identity order before any Cell, so writers never deadlock."""
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    if not cell_ids:
        return
    cells = await fetch_all_normalized(
        conn,
        """
        SELECT source_id::text AS source_id FROM cells
        WHERE tenant_id = %(tenant_id)s AND id::text = ANY(%(cell_ids)s)
        """,
        {"tenant_id": tenant_id, "cell_ids": sorted(map(str, cell_ids))},
    )
    if len(cells) != len(cell_ids):
        raise BrainValidationError(_CELL_NOT_CURRENT)
    source_ids = sorted({row_text(row, "source_id") for row in cells})
    rows = await fetch_all_normalized(
        conn,
        """
        SELECT source_id::text AS source_id FROM cell_sources
        WHERE tenant_id = %(tenant_id)s AND source_id::text = ANY(%(source_ids)s)
        ORDER BY source_id FOR SHARE
        """,
        {"tenant_id": tenant_id, "source_ids": source_ids},
    )
    if [row.get("source_id") for row in rows] != source_ids:
        raise BrainValidationError(_CELL_NOT_CURRENT)


async def _postgres_cells(
    conn: PgConnection,
    *,
    tenant_id: str,
    subject: EngramVerifiedSubject,
    cell_ids: set[UUID],
    lock: bool,
) -> tuple[EngramDependencyReceipt, ...]:
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    if not cell_ids:
        return ()
    rows = await fetch_all_normalized(
        conn,
        """
        SELECT cell.id::text AS cell_id, cell.content_hash, cell.scope_path::text AS scope_path, cell.source_type,
               cell.visibility, cell.user_id AS cell_owner_user_id, source.source_id::text AS source_id,
               source.current_revision_id::text AS source_revision_id,
               source.user_id AS source_owner_user_id, source.visibility AS source_visibility,
               source.redaction_status, revision.manifest_hash
        FROM cells AS cell
        JOIN cell_sources AS source
          ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
        JOIN cell_source_revisions AS revision
          ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
         AND revision.revision_id = source.current_revision_id
        JOIN cell_source_revision_cells AS manifest
          ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
         AND manifest.revision_id = source.current_revision_id AND manifest.cell_id::text = cell.id::text
         AND manifest.record_key = cell.source_record_key AND manifest.content_hash = cell.content_hash
        WHERE cell.tenant_id = %(tenant_id)s AND cell.id::text = ANY(%(cell_ids)s)
          AND source.state = 'active' AND cell.source_revision_id = source.current_revision_id
        ORDER BY source.source_id, cell.id
        """
        + (" FOR SHARE OF cell" if lock else ""),
        {"tenant_id": tenant_id, "cell_ids": sorted(map(str, cell_ids))},
    )
    return _current_cells(rows, cell_ids=cell_ids, subject=subject)


__all__ = ("postgres_dependencies", "sqlite_dependencies")
