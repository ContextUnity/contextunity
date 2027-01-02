"""Row decoding and currentness closure for CellEdge-owned Brain Cell evidence."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from uuid import UUID

from contextunity.core.cell_edges import CellEdgeRevisionRef, CellRelation
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_dict, is_object_list

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramEdgeDependencyReceipt


def _supporting_cell_ids(evidence_refs: object, review: object) -> tuple[UUID, ...]:
    """Return the complete Cell-owned evidence closure for one immutable edge revision."""
    references = _references(evidence_refs, field="evidence_refs")
    review_value = _json_object(review, field="review")
    review_ref = review_value.get("review_ref")
    if review_ref is not None:
        references += (review_ref,)
    cell_ids: set[UUID] = set()
    for reference in references:
        if not is_object_dict(reference) or reference.get("kind") != "brain_cell":
            raise BrainValidationError(
                "Engram CellEdge supporting evidence currentness is unavailable"
            )
        identifier = reference.get("id")
        if not isinstance(identifier, str):
            raise BrainValidationError("Engram CellEdge supporting evidence is invalid")
        try:
            cell_ids.add(UUID(identifier))
        except ValueError as exc:
            raise BrainValidationError("Engram CellEdge supporting evidence is invalid") from exc
    return tuple(sorted(cell_ids, key=str))


def edge_dependency_from_row(row: Mapping[str, object]) -> EngramEdgeDependencyReceipt:
    """Decode one current CellEdge revision row with its complete supporting Cell closure."""
    try:
        return EngramEdgeDependencyReceipt(
            edge_id=UUID(row_text(row, "edge_id")),
            revision_id=UUID(row_text(row, "revision_id")),
            content_hash=row_text(row, "content_hash"),
            source_cell_id=UUID(row_text(row, "source_cell_id")),
            target_cell_id=UUID(row_text(row, "target_cell_id")),
            relation=CellRelation(row_text(row, "relation")),
            supporting_cell_ids=_supporting_cell_ids(row.get("evidence_refs"), row.get("review")),
        )
    except ValueError as exc:
        raise BrainValidationError("Engram CellEdge evidence endpoints are invalid") from exc


def exact_edge_dependencies(
    rows: Sequence[Mapping[str, object]], references: Sequence[CellEdgeRevisionRef]
) -> tuple[EngramEdgeDependencyReceipt, ...]:
    """Decode current edge rows only when they are exactly the cited revisions."""
    cited = {(str(ref.edge_id), str(ref.revision_id), ref.content_hash) for ref in references}
    if {(row["edge_id"], row["revision_id"], row["content_hash"]) for row in rows} != cited:
        raise BrainValidationError("Engram CellEdge evidence is not an exact current revision")
    return tuple(edge_dependency_from_row(row) for row in rows)


def row_text(row: Mapping[str, object], field: str) -> str:
    """Return one required persisted text column or fail closed."""
    value = row.get(field)
    if isinstance(value, str):
        return value
    raise BrainValidationError(f"persisted Engram {field} is invalid")


def _references(value: object, *, field: str) -> tuple[object, ...]:
    decoded = _json_value(value, field=field)
    if not is_object_list(decoded):
        raise BrainValidationError("Engram CellEdge supporting evidence is invalid")
    return tuple(decoded)


def _json_object(value: object, *, field: str) -> dict[str, object]:
    decoded = _json_value(value, field=field)
    if not is_object_dict(decoded):
        raise BrainValidationError("Engram CellEdge supporting evidence is invalid")
    return decoded


def _json_value(value: object, *, field: str) -> object:
    if isinstance(value, str):
        try:
            return json_loads(value)
        except ValueError as exc:
            raise BrainValidationError(f"Engram CellEdge {field} is invalid") from exc
    return value


__all__ = ("edge_dependency_from_row", "exact_edge_dependencies", "row_text")
