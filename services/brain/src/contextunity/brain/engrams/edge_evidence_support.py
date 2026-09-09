"""Currentness closure for CellEdge-owned Brain Cell evidence."""

from __future__ import annotations

from uuid import UUID

from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_dict, is_object_list

from contextunity.brain.core.exceptions import BrainValidationError


def supporting_cell_ids(evidence_refs: object, review: object) -> tuple[UUID, ...]:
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


__all__ = ("supporting_cell_ids",)
