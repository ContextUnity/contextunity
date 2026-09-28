"""Strict model-output contract for a manual User Engram operation."""

from __future__ import annotations

from typing import Self
from uuid import UUID

from pydantic import ConfigDict, Field, StrictFloat, StrictStr, model_validator

from .engram_provenance import EngramEvidenceRef, engram_evidence_identity
from .engrams import (
    ENGRAM_MAX_EVIDENCE_REFS,
    ENGRAM_MAX_LINKED_CELLS,
    ENGRAM_MAX_MARKDOWN_BYTES,
    EngramKind,
)
from .sdk.types import StrictPayloadModel


class UserServiceEngramDraftV2(StrictPayloadModel):
    """Model output bound to the selected evidence of one exact User audience."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    markdown: StrictStr = Field(min_length=1)
    kind: EngramKind
    linked_cell_ids: tuple[UUID, ...] = Field(min_length=1, max_length=ENGRAM_MAX_LINKED_CELLS)
    evidence_refs: tuple[EngramEvidenceRef, ...] = Field(min_length=1, max_length=ENGRAM_MAX_EVIDENCE_REFS)
    submitted_confidence: StrictFloat = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_draft(self) -> Self:
        """Require bounded Markdown and unique canonical User evidence."""
        if len(self.markdown.encode("utf-8")) > ENGRAM_MAX_MARKDOWN_BYTES:
            raise ValueError("markdown exceeds the 256 KiB UTF-8 limit")
        if len(set(self.linked_cell_ids)) != len(self.linked_cell_ids):
            raise ValueError("linked_cell_ids must be unique")
        identities = tuple(engram_evidence_identity(item) for item in self.evidence_refs)
        if len(set(identities)) != len(identities):
            raise ValueError("evidence_refs must be unique")
        return self


__all__ = ["UserServiceEngramDraftV2"]
