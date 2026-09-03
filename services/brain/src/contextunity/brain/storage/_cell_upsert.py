"""Canonical validation and normalization for transactional BrainCell writes."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.search_cells import (
    CellKind,
    CellVisibility,
    validate_cell_kind,
    validate_cell_visibility,
    validate_source_type,
)
from contextunity.core.types import JsonDict

from contextunity.brain.cell_confidence import cap_confidence
from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.protocols.cells import CellUpsertInput


@dataclass(frozen=True, slots=True)
class PreparedCellUpsert:
    """Validated write values shared by each storage backend transaction."""

    cell_id: str
    user_id: str | None
    cell_kind: CellKind
    source_type: str
    source_ref: str | None
    content: str
    metadata: JsonDict
    scope_path: str | None
    content_hash: str
    confidence: float
    visibility: CellVisibility


def prepare_cell_upserts(
    *, tenant_id: str, cells: Sequence[CellUpsertInput]
) -> tuple[PreparedCellUpsert, ...]:
    """Validate every input before a backend transaction can mutate storage."""
    return tuple(_prepare_cell_upsert(tenant_id=tenant_id, cell=cell) for cell in cells)


def _prepare_cell_upsert(*, tenant_id: str, cell: CellUpsertInput) -> PreparedCellUpsert:
    cell_kind = validate_cell_kind(cell.cell_kind)
    visibility = validate_cell_visibility(cell.visibility)
    source_type = validate_source_type(cell.source_type or "manual")
    try:
        content_hash = canonical_braincell_content_hash(
            identity=braincell_identity_input(
                source_type=cell.source_type,
                metadata=cell.metadata,
            ),
            tenant_id=tenant_id,
            user_id=cell.user_id,
            cell_kind=cell_kind,
            content=cell.content,
        )
    except ValueError as exc:
        raise BrainCellDataContractError(
            "BrainCell identity input violates canonical source policy"
        ) from exc
    if cell.content_hash is not None and cell.content_hash != content_hash:
        raise BrainCellDataContractError(
            "Caller-supplied BrainCell content_hash does not match canonical identity"
        )
    metadata = JsonDict(dict(cell.metadata or {}))
    confidence = cap_confidence(source_type, cell.confidence)
    metadata.update(
        {
            "cell_kind": cell_kind,
            "confidence": confidence,
            "visibility": visibility,
        }
    )
    if cell.source_ref is not None:
        metadata["source_ref"] = cell.source_ref
    cell_id = cell.cell_id or str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}:{content_hash}"))
    return PreparedCellUpsert(
        cell_id=cell_id,
        user_id=cell.user_id,
        cell_kind=cell_kind,
        source_type=source_type,
        source_ref=cell.source_ref,
        content=cell.content,
        metadata=metadata,
        scope_path=cell.scope_path,
        content_hash=content_hash,
        confidence=confidence,
        visibility=visibility,
    )
