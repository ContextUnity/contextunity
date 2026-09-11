"""Brain-owned canonical source materialization for closed Engram View references."""

from __future__ import annotations

from uuid import UUID

from contextunity.core.engram_view import (
    EngramViewBrainCellSource,
    EngramViewCellEdgeSource,
    EngramViewIndex,
    EngramViewSource,
)
from contextunity.core.engrams import (
    CellEdgeRevisionRef,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramRecord,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import JsonDict

from contextunity.brain.storage.contracts import BrainStorageProtocol


async def materialize_engram_view_source(
    *,
    storage: BrainStorageProtocol,
    tenant_id: str,
    user_id: str,
    project_id: str,
    scope: SearchScope,
    record: EngramRecord,
    view: EngramViewIndex,
    reference: EngramEvidenceRef,
) -> EngramViewSource | None:
    """Read one current canonical source only when its exact closed pin remains valid."""
    if reference not in record.evidence_refs or reference not in view.references:
        return None
    if isinstance(reference, EngramEvidenceUuidRef):
        if reference.kind != "brain_cell":
            return None
        expected_hash = _dependency_hash(record, reference.id)
        if expected_hash is None:
            return None
        row = await storage.get_cell(
            tenant_id=tenant_id,
            cell_id=str(reference.id),
            user_id=user_id,
            project_id=project_id,
            scope=scope,
        )
        return _brain_cell_source(row, expected_hash)
    if not isinstance(reference, CellEdgeRevisionRef):
        return None
    edge = await storage.get_cell_edge_revision(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        scope=scope,
        reference=reference,
    )
    if edge is None:
        return None
    return EngramViewCellEdgeSource(content_hash=reference.content_hash, edge=edge)


async def materialize_engram_view_cells(
    *,
    storage: BrainStorageProtocol,
    tenant_id: str,
    user_id: str,
    project_id: str,
    scope: SearchScope,
    record: EngramRecord,
    view: EngramViewIndex,
    cell_ids: tuple[UUID, ...],
) -> tuple[EngramViewBrainCellSource, ...] | None:
    """Read every requested current BrainCell or reject the entire bounded request."""
    if len(set(cell_ids)) != len(cell_ids):
        return None
    sources: list[EngramViewBrainCellSource] = []
    for cell_id in cell_ids:
        reference = EngramEvidenceUuidRef(kind="brain_cell", id=cell_id)
        source = await materialize_engram_view_source(
            storage=storage,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            scope=scope,
            record=record,
            view=view,
            reference=reference,
        )
        if not isinstance(source, EngramViewBrainCellSource):
            return None
        sources.append(source)
    return tuple(sources)


def _dependency_hash(record: EngramRecord, cell_id: UUID) -> str | None:
    for dependency in record.provenance.dependencies:
        if dependency.cell_id == cell_id:
            return dependency.content_hash
    return None


def _brain_cell_source(
    row: JsonDict | None, expected_hash: str
) -> EngramViewBrainCellSource | None:
    """Narrow one canonical storage row and bind it to its immutable dependency hash."""
    if row is None:
        return None
    try:
        source = EngramViewBrainCellSource.model_validate(
            {
                "cell_id": row["id"],
                "cell_kind": row["cell_kind"],
                "content": row["content"],
                "content_hash": row["content_hash"],
                "source_type": row["source_type"],
                "source_ref": row["source_ref"],
                "scope_path": row["scope_path"],
                "confidence": row["confidence"],
                "visibility": row["visibility"],
                "metadata": row["metadata"],
            }
        )
    except (KeyError, TypeError, ValueError):
        return None
    return source if source.content_hash == expected_hash else None


__all__ = ("materialize_engram_view_cells", "materialize_engram_view_source")
