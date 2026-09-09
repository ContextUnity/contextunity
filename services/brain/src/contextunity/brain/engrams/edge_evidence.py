"""Backend-parity resolution of current immutable CellEdge Engram evidence."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING
from uuid import UUID

from contextunity.core.cell_edges import CellEdgeRevisionRef
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEvidenceRef,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramEdgeDependencyReceipt,
    EngramResolvedDependencies,
)
from contextunity.brain.engrams.edge_evidence_receipts import dependency_receipt, provenance_receipt
from contextunity.brain.engrams.edge_evidence_support import supporting_cell_ids

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection


def sqlite_dependencies(
    db: sqlite3.Connection,
    *,
    tenant_id: str,
    user_id: str,
    linked_cell_ids: tuple[UUID, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...],
) -> EngramResolvedDependencies:
    """Resolve exact current SQLite evidence into one immutable receipt."""
    provenance_cell_ids = set(linked_cell_ids)
    currentness_cell_ids = set(linked_cell_ids)
    edge_dependencies: list[EngramEdgeDependencyReceipt] = []
    for reference in evidence_refs:
        if reference.kind == "brain_cell":
            provenance_cell_ids.add(reference.id)
            currentness_cell_ids.add(reference.id)
        elif reference.kind == "cell_edge_revision":
            edge_dependency, supporting_ids = _sqlite_edge_dependency(
                db, tenant_id=tenant_id, reference=reference
            )
            edge_dependencies.append(edge_dependency)
            provenance_cell_ids.update(
                (edge_dependency.source_cell_id, edge_dependency.target_cell_id)
            )
            currentness_cell_ids.update(
                (edge_dependency.source_cell_id, edge_dependency.target_cell_id, *supporting_ids)
            )
        else:
            raise BrainValidationError(
                f"Engram evidence owner currentness is unavailable for {reference.kind!r}"
            )
    dependencies = {
        cell_id: _sqlite_dependency(db, tenant_id=tenant_id, user_id=user_id, cell_id=cell_id)
        for cell_id in currentness_cell_ids
    }
    return EngramResolvedDependencies(
        provenance=provenance_receipt(
            tuple(dependencies[cell_id] for cell_id in sorted(provenance_cell_ids, key=str)),
            evidence_refs,
        ),
        edge_dependencies=tuple(
            sorted(edge_dependencies, key=lambda item: (str(item.edge_id), str(item.revision_id)))
        ),
    )


def _sqlite_edge_dependency(
    db: sqlite3.Connection, *, tenant_id: str, reference: CellEdgeRevisionRef
) -> tuple[EngramEdgeDependencyReceipt, tuple[UUID, ...]]:
    row = db.execute(
        """
        SELECT revision.edge_id, revision.revision_id, revision.content_hash,
               revision.source_cell_id, revision.target_cell_id, revision.evidence_refs, revision.review
        FROM cell_edges AS edge
        JOIN cell_edge_revisions AS revision
          ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id
         AND revision.revision_id = edge.current_revision_id
        WHERE edge.tenant_id = ? AND edge.edge_id = ? AND revision.revision_id = ?
          AND revision.content_hash = ?
        """,
        (tenant_id, str(reference.edge_id), str(reference.revision_id), reference.content_hash),
    ).fetchone()
    if row is None:
        raise BrainValidationError("Engram CellEdge evidence is not an exact current revision")
    try:
        dependency = EngramEdgeDependencyReceipt(
            edge_id=UUID(_sqlite_text(row, "edge_id")),
            revision_id=UUID(_sqlite_text(row, "revision_id")),
            content_hash=_sqlite_text(row, "content_hash"),
            source_cell_id=UUID(_sqlite_text(row, "source_cell_id")),
            target_cell_id=UUID(_sqlite_text(row, "target_cell_id")),
        )
        return dependency, supporting_cell_ids(row["evidence_refs"], row["review"])
    except ValueError as exc:
        raise BrainValidationError("Engram CellEdge evidence endpoints are invalid") from exc


def _sqlite_dependency(
    db: sqlite3.Connection, *, tenant_id: str, user_id: str, cell_id: UUID
) -> EngramDependencyReceipt:
    row = db.execute(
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
        WHERE cell.tenant_id = ? AND cell.id = ? AND source.state = 'active'
          AND cell.source_revision_id = source.current_revision_id
        """,
        (tenant_id, str(cell_id)),
    ).fetchone()
    if row is None:
        raise BrainValidationError(
            "Engram Cell dependency is not current through its source manifest"
        )
    return dependency_receipt(
        cell_id=_sqlite_text(row, "cell_id"),
        content_hash=_sqlite_text(row, "content_hash"),
        source_id=_sqlite_text(row, "source_id"),
        source_revision_id=_sqlite_text(row, "source_revision_id"),
        manifest_hash=_sqlite_text(row, "manifest_hash"),
        scope_path=row["scope_path"],
        visibility=_sqlite_text(row, "visibility"),
        source_visibility=_sqlite_text(row, "source_visibility"),
        redaction_status=_sqlite_text(row, "redaction_status"),
        source_type=_sqlite_text(row, "source_type"),
        cell_owner=row["cell_owner_user_id"],
        source_owner=row["source_owner_user_id"],
        user_id=user_id,
    )


def _sqlite_text(row: sqlite3.Row, field: str) -> str:
    value = row[field]
    if isinstance(value, str):
        return value
    raise BrainValidationError(f"persisted Engram {field} is invalid")


async def postgres_dependencies(
    conn: PgConnection,
    *,
    tenant_id: str,
    user_id: str,
    linked_cell_ids: tuple[UUID, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...],
) -> EngramResolvedDependencies:
    """Lock source dependencies before edges, then recheck immutable edge evidence."""
    provenance_cell_ids = set(linked_cell_ids)
    currentness_cell_ids = set(linked_cell_ids)
    edge_refs: dict[tuple[UUID, UUID, str], CellEdgeRevisionRef] = {}
    for reference in evidence_refs:
        if reference.kind == "brain_cell":
            provenance_cell_ids.add(reference.id)
            currentness_cell_ids.add(reference.id)
        elif reference.kind == "cell_edge_revision":
            edge_refs[(reference.edge_id, reference.revision_id, reference.content_hash)] = (
                reference
            )
        else:
            raise BrainValidationError(
                f"Engram evidence owner currentness is unavailable for {reference.kind!r}"
            )
    resolved_edges = [
        (
            reference,
            *await _postgres_edge_dependency(conn, tenant_id=tenant_id, reference=reference),
        )
        for _, reference in sorted(edge_refs.items(), key=lambda item: item[0])
    ]
    for _, edge_dependency, supporting_ids in resolved_edges:
        provenance_cell_ids.update((edge_dependency.source_cell_id, edge_dependency.target_cell_id))
        currentness_cell_ids.update(
            (edge_dependency.source_cell_id, edge_dependency.target_cell_id, *supporting_ids)
        )
    ordered_cell_ids = await _postgres_source_cell_order(
        conn, tenant_id=tenant_id, cell_ids=currentness_cell_ids
    )
    await _lock_postgres_sources(
        conn, tenant_id=tenant_id, source_ids={source_id for source_id, _ in ordered_cell_ids}
    )
    dependencies: list[EngramDependencyReceipt] = []
    for _, cell_id in ordered_cell_ids:
        dependency = await _postgres_dependency(
            conn, tenant_id=tenant_id, user_id=user_id, cell_id=cell_id
        )
        if cell_id in provenance_cell_ids:
            dependencies.append(dependency)
    for reference, expected, expected_supporting_ids in resolved_edges:
        edge_dependency, supporting_ids = await _postgres_edge_dependency(
            conn, tenant_id=tenant_id, reference=reference, lock=True
        )
        if edge_dependency != expected or supporting_ids != expected_supporting_ids:
            raise BrainValidationError(
                "Engram CellEdge evidence changed before its head was locked"
            )
        for cell_id in (
            edge_dependency.source_cell_id,
            edge_dependency.target_cell_id,
            *supporting_ids,
        ):
            _ = await _postgres_dependency(
                conn, tenant_id=tenant_id, user_id=user_id, cell_id=cell_id
            )
    return EngramResolvedDependencies(
        provenance=provenance_receipt(tuple(dependencies), evidence_refs),
        edge_dependencies=tuple(edge_dependency for _, edge_dependency, _ in resolved_edges),
    )


async def _postgres_edge_dependency(
    conn: PgConnection, *, tenant_id: str, reference: CellEdgeRevisionRef, lock: bool = False
) -> tuple[EngramEdgeDependencyReceipt, tuple[UUID, ...]]:
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    rows = await fetch_all_normalized(
        conn,
        """
        SELECT revision.edge_id::text AS edge_id, revision.revision_id::text AS revision_id,
               revision.content_hash, revision.source_cell_id::text AS source_cell_id,
               revision.target_cell_id::text AS target_cell_id, revision.evidence_refs, revision.review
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
        dependency = EngramEdgeDependencyReceipt(
            edge_id=UUID(_mapping_text(rows[0], "edge_id")),
            revision_id=UUID(_mapping_text(rows[0], "revision_id")),
            content_hash=_mapping_text(rows[0], "content_hash"),
            source_cell_id=UUID(_mapping_text(rows[0], "source_cell_id")),
            target_cell_id=UUID(_mapping_text(rows[0], "target_cell_id")),
        )
        return dependency, supporting_cell_ids(rows[0].get("evidence_refs"), rows[0].get("review"))
    except ValueError as exc:
        raise BrainValidationError("Engram CellEdge evidence endpoints are invalid") from exc


async def _postgres_source_cell_order(
    conn: PgConnection, *, tenant_id: str, cell_ids: set[UUID]
) -> tuple[tuple[str, UUID], ...]:
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    rows = await fetch_all_normalized(
        conn,
        """
        SELECT id::text AS cell_id, source_id::text AS source_id
        FROM cells
        WHERE tenant_id = %(tenant_id)s AND id::text = ANY(%(cell_ids)s)
        ORDER BY source_id, id
        """,
        {"tenant_id": tenant_id, "cell_ids": sorted(map(str, cell_ids))},
    )
    if len(rows) != len(cell_ids):
        raise BrainValidationError(
            "Engram Cell dependency is not current through its source manifest"
        )
    try:
        return tuple(
            (_mapping_text(row, "source_id"), UUID(_mapping_text(row, "cell_id"))) for row in rows
        )
    except ValueError as exc:
        raise BrainValidationError(
            "Engram Cell dependency is not current through its source manifest"
        ) from exc


async def _lock_postgres_sources(
    conn: PgConnection, *, tenant_id: str, source_ids: set[str]
) -> None:
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    ordered_source_ids = sorted(source_ids)
    rows = await fetch_all_normalized(
        conn,
        """
        SELECT source_id::text AS source_id FROM cell_sources
        WHERE tenant_id = %(tenant_id)s AND source_id::text = ANY(%(source_ids)s)
        ORDER BY source_id FOR SHARE
        """,
        {"tenant_id": tenant_id, "source_ids": ordered_source_ids},
    )
    if [row.get("source_id") for row in rows] != ordered_source_ids:
        raise BrainValidationError(
            "Engram Cell dependency is not current through its source manifest"
        )


async def _postgres_dependency(
    conn: PgConnection,
    *,
    tenant_id: str,
    user_id: str,
    cell_id: UUID,
) -> EngramDependencyReceipt:
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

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
        WHERE cell.tenant_id = %(tenant_id)s AND cell.id::text = %(cell_id)s
          AND source.state = 'active' AND cell.source_revision_id = source.current_revision_id
        FOR SHARE OF cell
        """,
        {"tenant_id": tenant_id, "cell_id": str(cell_id)},
    )
    if len(rows) != 1:
        raise BrainValidationError(
            "Engram Cell dependency is not current through its source manifest"
        )
    row = rows[0]
    return dependency_receipt(
        cell_id=_mapping_text(row, "cell_id"),
        content_hash=_mapping_text(row, "content_hash"),
        source_id=_mapping_text(row, "source_id"),
        source_revision_id=_mapping_text(row, "source_revision_id"),
        manifest_hash=_mapping_text(row, "manifest_hash"),
        scope_path=row.get("scope_path"),
        visibility=_mapping_text(row, "visibility"),
        source_visibility=_mapping_text(row, "source_visibility"),
        redaction_status=_mapping_text(row, "redaction_status"),
        source_type=_mapping_text(row, "source_type"),
        cell_owner=row.get("cell_owner_user_id"),
        source_owner=row.get("source_owner_user_id"),
        user_id=user_id,
    )


def _mapping_text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str):
        return value
    raise BrainValidationError(f"persisted Engram {field} is invalid")


__all__ = ("postgres_dependencies", "sqlite_dependencies")
