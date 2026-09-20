"""Strict transport contracts for disposable Brain-owned Engram Views."""

from __future__ import annotations

import hashlib
from typing import Annotated, Literal, Self, TypeAlias
from uuid import UUID

from pydantic import ConfigDict, Field, StrictInt, model_validator

from .cell_edges import CellEdgeProjection
from .engram_view_sections import (
    ENGRAM_VIEW_MAX_SECTION_BYTES,
    EngramViewEvidenceCell,
    EngramViewEvidenceCellEdge,
    EngramViewEvidenceRow,
    EngramViewEvidenceSection,
    EngramViewSection,
)
from .engrams import CellEdgeRevisionRef, EngramEvidenceRef, EngramEvidenceUuidRef, EngramRecord
from .narrowing import as_json_dict_list
from .parsing import json_dumps
from .sdk.types import StrictPayloadModel
from .search_cells import CellKind, CellVisibility, ScopePath, SearchScope, SourceType
from .types import ContextUnitPayload, JsonDict, is_object_dict

ENGRAM_VIEW_MAX_LINES = 256
ENGRAM_VIEW_MAX_SECTIONS = 16
ENGRAM_VIEW_MAX_REFERENCES = 128
ENGRAM_VIEW_MAX_CELLS = 128
EngramViewStatus: TypeAlias = Literal["generated", "fidelity_failed", "fallback_used", "regenerated"]
EngramViewPinState: TypeAlias = Literal["pin_set", "pin_degraded", "pin_stale", "pin_refreshed"]
EngramViewCodecDecision: TypeAlias = Literal["json"]


class EngramViewLine(StrictPayloadModel):
    """One addressable summary line, never a canonical Markdown offset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    line_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=4_096)


class EngramViewCell(StrictPayloadModel):
    """A bounded closed cell reference returned by a token-scoped view read."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cell_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: str | None = Field(default=None, max_length=256)


class EngramViewBrainCellSource(StrictPayloadModel):
    """One current canonical BrainCell materialized under a closed View reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["brain_cell"] = "brain_cell"
    cell_id: UUID
    cell_kind: CellKind
    content: str
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    source_type: SourceType
    source_ref: str | None = Field(default=None, max_length=2048)
    scope_path: ScopePath | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    visibility: CellVisibility
    metadata: JsonDict


class EngramViewCellEdgeSource(StrictPayloadModel):
    """One exact current CellEdge revision materialized under its closed reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["cell_edge_revision"] = "cell_edge_revision"
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    edge: CellEdgeProjection


class EngramViewPromptCacheMetadata(StrictPayloadModel):
    """Non-sensitive, source-bound cache identity derived only from a canonical parent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["brain_engram_view_prompt_cache/v1"] = "brain_engram_view_prompt_cache/v1"
    prompt_cache_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent_engram_id: UUID
    parent_revision: StrictInt = Field(ge=1)
    parent_source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent_cache_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent_scope_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent_cache_stability: Literal["source_bound"]

    @classmethod
    def from_parent(cls, record: EngramRecord) -> Self:
        """Derive opaque metadata without copying parent Markdown or scope content."""
        scope_payload = json_dumps(record.cache_scope.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        scope_hash = hashlib.sha256(scope_payload.encode("utf-8")).hexdigest()
        parent = {
            "version": "brain_engram_view_prompt_cache/v1",
            "parent_engram_id": str(record.engram_id),
            "parent_revision": record.revision,
            "parent_source_hash": record.source_hash,
            "parent_scope_hash": scope_hash,
        }
        parent_payload = json_dumps(parent, sort_keys=True, ensure_ascii=False)
        return cls(
            prompt_cache_key=hashlib.sha256(parent_payload.encode("utf-8")).hexdigest(),
            parent_engram_id=record.engram_id,
            parent_revision=record.revision,
            parent_source_hash=record.source_hash,
            parent_cache_key=record.cache_key,
            parent_scope_hash=scope_hash,
            parent_cache_stability=record.cache_stability,
        )

    def matches_parent(self, record: EngramRecord) -> bool:
        """Report exact derivation equality; this does not authorize cache use."""
        return self == self.from_parent(record)


EngramViewSource: TypeAlias = Annotated[
    EngramViewBrainCellSource | EngramViewCellEdgeSource,
    Field(discriminator="kind"),
]


class EngramViewIndex(StrictPayloadModel):
    """Persisted disposable projection pinned to an exact canonical Engram revision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    revision: StrictInt = Field(ge=1)
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    parent_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt_cache_metadata: EngramViewPromptCacheMetadata
    lines: tuple[EngramViewLine, ...] = Field(min_length=1, max_length=ENGRAM_VIEW_MAX_LINES)
    sections: tuple[EngramViewSection, ...] = Field(max_length=ENGRAM_VIEW_MAX_SECTIONS)
    references: tuple[EngramEvidenceRef, ...] = Field(max_length=ENGRAM_VIEW_MAX_REFERENCES)
    token_estimate: StrictInt = Field(ge=0, le=100_000)
    token_reduction_percent: StrictInt = Field(ge=0, le=100)
    codec_decision: EngramViewCodecDecision
    status: EngramViewStatus
    pin_state: EngramViewPinState

    @model_validator(mode="after")
    def validate_prompt_cache_parent(self) -> Self:
        """Invalidate a derived cache receipt when its View parent pins differ."""
        metadata = self.prompt_cache_metadata
        if metadata.parent_engram_id != self.engram_id or metadata.parent_revision != self.revision:
            raise ValueError("Engram View prompt cache parent identity does not match View")
        if metadata.parent_source_hash != self.source_hash:
            raise ValueError("Engram View prompt cache parent source hash does not match View")
        return self

    def matches_parent(self, record: EngramRecord) -> bool:
        """Report whether every persisted parent and derived cache pin remains canonical."""
        return (
            self.engram_id == record.engram_id
            and self.revision == record.revision
            and self.source_hash == record.source_hash
            and self.parent_content_hash == record.content_hash
            and self.prompt_cache_metadata.matches_parent(record)
        )

    def canonical_digest(self) -> str:
        """Return the deterministic integrity receipt for served view content."""
        payload = json_dumps(
            self.model_dump(mode="json", exclude={"content_hash"}),
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def decoded_sections(self) -> tuple[EngramViewEvidenceSection, ...]:
        """Validate every persisted JSON section before it is served or bound."""
        try:
            return tuple(section.decoded() for section in self.sections)
        except (TypeError, ValueError) as exc:
            raise ValueError("Engram View section is invalid") from exc

    def bound_section(self, reference: EngramEvidenceRef) -> EngramViewEvidenceSection | None:
        """Return only the exact closed section authorized by one declared reference."""
        if reference not in self.references:
            return None
        sections = self.decoded_sections()
        if isinstance(reference, EngramEvidenceUuidRef):
            if reference.kind != "brain_cell":
                return None
            for section in sections:
                for row in section.rows:
                    if isinstance(row, EngramViewEvidenceCell) and row.cell_id == reference.id:
                        return EngramViewEvidenceSection(rows=(row,))
            return None
        if isinstance(reference, CellEdgeRevisionRef):
            for section in sections:
                for row in section.rows:
                    if (
                        isinstance(row, EngramViewEvidenceCellEdge)
                        and row.edge_id == reference.edge_id
                        and row.revision_id == reference.revision_id
                        and row.content_hash == reference.content_hash
                    ):
                        return EngramViewEvidenceSection(rows=(row,))
        return None


class EngramViewRequest(StrictPayloadModel):
    """Required authorization and freshness pins for all view reads."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    scope: SearchScope
    expected_revision: StrictInt = Field(ge=1)
    expected_source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class FocusEngramViewRequest(EngramViewRequest):
    """One bounded addressable line selector."""

    line_id: str = Field(min_length=1, max_length=128)


class ExpandEngramViewRequest(EngramViewRequest):
    """One closed evidence-reference selector."""

    reference: EngramEvidenceRef


class GetEngramViewCellsRequest(EngramViewRequest):
    """A bounded set of declared BrainCell identifiers."""

    cell_ids: tuple[UUID, ...] = Field(min_length=1, max_length=ENGRAM_VIEW_MAX_CELLS)


class EngramViewResponse(StrictPayloadModel):
    """Valid view response; unavailable views are represented only by absence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["view"] = "view"
    view: EngramViewIndex


class EngramMarkdownResponse(StrictPayloadModel):
    """Authorized canonical fallback, never a view substitute."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["markdown"] = "markdown"
    record: EngramRecord


class EngramViewFocusResponse(StrictPayloadModel):
    """Response to a bounded focus operation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["focus"] = "focus"
    line: EngramViewLine


class EngramViewExpandResponse(StrictPayloadModel):
    """Response to a closed-reference expansion operation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["expand"] = "expand"
    reference: EngramEvidenceRef
    source: EngramViewSource


class EngramViewCellsResponse(StrictPayloadModel):
    """Response to a bounded set of current canonical BrainCell sources."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["cells"] = "cells"
    cells: tuple[EngramViewBrainCellSource, ...] = Field(max_length=ENGRAM_VIEW_MAX_CELLS)


EngramGetResponse: TypeAlias = Annotated[
    EngramViewResponse | EngramMarkdownResponse,
    Field(discriminator="kind"),
]


def encode_engram_view_request(request: EngramViewRequest) -> ContextUnitPayload:
    """Encode the common pinned read contract at the SDK boundary."""
    return request.model_dump(mode="json")


def decode_engram_view_request(payload: ContextUnitPayload) -> EngramViewRequest:
    """Decode a strict common pinned read contract."""
    return EngramViewRequest.model_validate(payload)


def encode_engram_view_response(response: EngramViewResponse) -> ContextUnitPayload:
    """Encode a valid view only; unavailable remains a transport absence."""
    return response.model_dump(mode="json")


def decode_engram_view_response(payload: ContextUnitPayload) -> EngramViewResponse:
    """Decode only a validated view response, normalizing protobuf JSON integers."""
    normalized = dict(payload)
    raw_view = normalized.get("view")
    if not is_object_dict(raw_view):
        return EngramViewResponse.model_validate(normalized)
    view = dict(raw_view)
    for field in ("revision", "token_estimate", "token_reduction_percent"):
        value = view.get(field)
        if isinstance(value, float) and value.is_integer():
            view[field] = int(value)
    raw_cache_metadata = view.get("prompt_cache_metadata")
    if is_object_dict(raw_cache_metadata):
        cache_metadata = dict(raw_cache_metadata)
        parent_revision = cache_metadata.get("parent_revision")
        if isinstance(parent_revision, float) and parent_revision.is_integer():
            cache_metadata["parent_revision"] = int(parent_revision)
        view["prompt_cache_metadata"] = cache_metadata
    raw_sections = view.get("sections")
    sections = as_json_dict_list(raw_sections)
    if sections:
        if raw_sections != sections:
            return EngramViewResponse.model_validate(normalized)
        normalized_sections: list[JsonDict] = []
        for raw_section in sections:
            section = dict(raw_section)
            for field in ("token_count", "source_rows"):
                value = section.get(field)
                if isinstance(value, float) and value.is_integer():
                    section[field] = int(value)
            normalized_sections.append(section)
        view["sections"] = normalized_sections
    normalized["view"] = view
    return EngramViewResponse.model_validate(normalized)


def decode_engram_view_focus_response(payload: ContextUnitPayload) -> EngramViewFocusResponse:
    """Decode a strict focus response."""
    return EngramViewFocusResponse.model_validate(payload)


def decode_engram_view_expand_response(payload: ContextUnitPayload) -> EngramViewExpandResponse:
    """Decode a strict expansion response."""
    return EngramViewExpandResponse.model_validate(payload)


def decode_engram_view_cells_response(payload: ContextUnitPayload) -> EngramViewCellsResponse:
    """Decode a strict bounded cell response."""
    return EngramViewCellsResponse.model_validate(payload)


__all__ = (
    "ENGRAM_VIEW_MAX_CELLS",
    "ENGRAM_VIEW_MAX_LINES",
    "ENGRAM_VIEW_MAX_REFERENCES",
    "ENGRAM_VIEW_MAX_SECTIONS",
    "ENGRAM_VIEW_MAX_SECTION_BYTES",
    "EngramGetResponse",
    "EngramMarkdownResponse",
    "EngramViewCellsResponse",
    "EngramViewBrainCellSource",
    "EngramViewCell",
    "EngramViewCellEdgeSource",
    "EngramViewCodecDecision",
    "EngramViewEvidenceCell",
    "EngramViewEvidenceCellEdge",
    "EngramViewEvidenceRow",
    "EngramViewEvidenceSection",
    "EngramViewExpandResponse",
    "EngramViewFocusResponse",
    "EngramViewIndex",
    "EngramViewLine",
    "EngramViewPromptCacheMetadata",
    "EngramViewPinState",
    "EngramViewRequest",
    "EngramViewResponse",
    "EngramViewSection",
    "EngramViewStatus",
    "EngramViewSource",
    "ExpandEngramViewRequest",
    "FocusEngramViewRequest",
    "GetEngramViewCellsRequest",
    "decode_engram_view_request",
    "decode_engram_view_cells_response",
    "decode_engram_view_expand_response",
    "decode_engram_view_focus_response",
    "decode_engram_view_response",
    "encode_engram_view_request",
    "encode_engram_view_response",
)
