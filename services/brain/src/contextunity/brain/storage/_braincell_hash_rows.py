"""Typed, side-effect-free durable BrainCell hash row validation."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.core.exceptions import BrainCellDataContractError

from .braincell_hash_preflight import validate_persisted_braincell_content_hash


def validate_persisted_braincell_hash_rows(rows: Iterable[Sequence[object]]) -> None:
    """Validate every selected durable Cell row without normalizing or writing it."""
    for row in rows:
        _validate_persisted_braincell_hash_row(row)


def _validate_persisted_braincell_hash_row(row: Sequence[object]) -> None:
    if len(row) != 7:
        raise BrainCellDataContractError("Persisted BrainCell hash row has an invalid shape")
    tenant_id = _required_text(row[0], "tenant_id")
    user_id = _optional_text(row[1], "user_id")
    cell_kind = _required_text(row[2], "cell_kind")
    source_type = _optional_text(row[3], "source_type")
    content = _required_text(row[4], "content")
    metadata = _struct_data(row[5])
    content_hash = _required_text(row[6], "content_hash")
    validate_persisted_braincell_content_hash(
        tenant_id=tenant_id,
        user_id=user_id,
        cell_kind=cell_kind,
        source_type=source_type,
        content=content,
        metadata=metadata,
        content_hash=content_hash,
    )


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise BrainCellDataContractError(f"Persisted BrainCell {field_name} must be text")
    return value


def _optional_text(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise BrainCellDataContractError(f"Persisted BrainCell {field_name} must be text or null")
    return value


def _struct_data(value: object) -> JsonDict:
    raw = _required_text(value, "struct_data")
    try:
        decoded = json_loads(raw)
    except ValueError as exc:
        raise BrainCellDataContractError(
            "Persisted BrainCell struct_data must be a JSON object"
        ) from exc
    if not is_json_dict(decoded):
        raise BrainCellDataContractError("Persisted BrainCell struct_data must be a JSON object")
    return decoded


__all__ = ["validate_persisted_braincell_hash_rows"]
