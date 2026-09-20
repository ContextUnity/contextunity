"""Typed JSON evidence sections for disposable Engram View projections."""

from __future__ import annotations

import hashlib
from typing import Annotated, Literal, Self, TypeAlias
from uuid import UUID

from pydantic import ConfigDict, Field, StrictInt, model_validator

from .cell_edges import CellRelation
from .parsing import json_loads
from .sdk.types import StrictPayloadModel

ENGRAM_VIEW_MAX_SECTION_BYTES = 65_536
ENGRAM_VIEW_MAX_SECTION_ROWS = 128


class EngramViewEvidenceCell(StrictPayloadModel):
    """One closed canonical-cell reference in a JSON View evidence section."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["brain_cell"] = "brain_cell"
    cell_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: str | None = Field(default=None, max_length=256)


class EngramViewEvidenceCellEdge(StrictPayloadModel):
    """One closed canonical edge-revision reference in a JSON View evidence section."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["cell_edge_revision"] = "cell_edge_revision"
    edge_id: UUID
    revision_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    relation: CellRelation


EngramViewEvidenceRow: TypeAlias = Annotated[
    EngramViewEvidenceCell | EngramViewEvidenceCellEdge,
    Field(discriminator="kind"),
]


class EngramViewEvidenceSection(StrictPayloadModel):
    """The typed JSON value persisted by one disposable View evidence section."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rows: tuple[EngramViewEvidenceRow, ...] = Field(max_length=ENGRAM_VIEW_MAX_SECTION_ROWS)


class EngramViewSection(StrictPayloadModel):
    """An integrity-checked JSON-only serialized View evidence section."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    codec: Literal["json"] = "json"
    payload: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    token_count: StrictInt = Field(ge=0, le=100_000)
    source_rows: StrictInt = Field(ge=0, le=ENGRAM_VIEW_MAX_SECTION_ROWS)

    @model_validator(mode="after")
    def validate_json_payload(self) -> Self:
        """Reject malformed, altered, or non-JSON derived evidence before serving it."""
        if len(self.payload.encode("utf-8")) > ENGRAM_VIEW_MAX_SECTION_BYTES:
            raise ValueError("Engram View JSON section exceeds the byte limit")
        if hashlib.sha256(self.payload.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("Engram View JSON section content hash mismatch")
        try:
            section = EngramViewEvidenceSection.model_validate(json_loads(self.payload))
        except (TypeError, ValueError) as exc:
            raise ValueError("Engram View section payload is not typed JSON") from exc
        if len(section.rows) != self.source_rows:
            raise ValueError("Engram View JSON section source row count mismatch")
        return self

    def decoded(self) -> EngramViewEvidenceSection:
        """Return the already validated typed JSON evidence value."""
        return EngramViewEvidenceSection.model_validate(json_loads(self.payload))


__all__ = (
    "ENGRAM_VIEW_MAX_SECTION_BYTES",
    "EngramViewEvidenceCell",
    "EngramViewEvidenceCellEdge",
    "EngramViewEvidenceRow",
    "EngramViewEvidenceSection",
    "EngramViewSection",
)
