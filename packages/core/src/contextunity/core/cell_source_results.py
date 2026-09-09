"""Transition request and receipt models for Cell-source lifecycle codecs."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field

from .cell_source import (
    CELL_SOURCE_DELETE_SCHEMA,
    CELL_SOURCE_MAX_RECORDS,
    CELL_SOURCE_RESULT_SCHEMA,
    CellSourceOutcome,
    CellSourceRef,
    CellSourceState,
    CellSourceSubject,
    CellSourceWireModel,
)
from .search_cells import ScopePath


class DeleteCellSourceCommand(CellSourceWireModel):
    """CAS-bound logical-delete or policy-gated purge request for one source."""

    schema_version: Literal["contextunity.cell-source-delete/v1"] = Field(
        default=CELL_SOURCE_DELETE_SCHEMA,
        validation_alias="schema",
        serialization_alias="schema",
    )
    operation_id: UUID
    subject: CellSourceSubject
    source: CellSourceRef
    scope_path: ScopePath | None
    expected_revision_id: UUID
    purge: bool = False


class CellSourceResult(CellSourceWireModel):
    """Applied aggregate transition receipt returned by Brain."""

    schema_version: Literal["contextunity.cell-source-result/v1"] = Field(
        default=CELL_SOURCE_RESULT_SCHEMA,
        validation_alias="schema",
        serialization_alias="schema",
    )
    outcome: CellSourceOutcome
    replayed: bool = False
    source_id: UUID
    revision_id: UUID
    previous_revision_id: UUID | None
    state: CellSourceState
    record_count: int = Field(ge=0, le=CELL_SOURCE_MAX_RECORDS)
    embedding_jobs_queued: int = Field(default=0, ge=0)


__all__ = ("CellSourceResult", "DeleteCellSourceCommand")
