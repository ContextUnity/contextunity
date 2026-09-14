"""Canonical unversioned SearchCells contract."""

from __future__ import annotations

import re
from base64 import b32encode
from typing import Annotated, Literal, Self

from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import JsonDict
from pydantic import AfterValidator, ConfigDict, Field, StringConstraints, model_validator

SEARCH_SCOPE_MAX_DEPTH = 64
_SCOPE_PATH_PATTERN = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*$")
type CellVisibility = Literal["private", "tenant", "public"]
type RetrievalStrategy = Literal["keyword", "semantic"]
_CELL_VISIBILITIES: dict[str, CellVisibility] = {
    "private": "private",
    "tenant": "tenant",
    "public": "public",
}
CELL_VISIBILITIES = frozenset(_CELL_VISIBILITIES)
# Known producer labels; the wire/storage contract remains bounded-open for legacy labels.
SOURCE_TYPES = frozenset(
    {
        "video",
        "book",
        "qa",
        "web",
        "knowledge",
        "documentation",
        "product",
        "dealer_product",
        "auto_extract",
        "manual",
        "synthesis",
        "test",
        "config",
        "runbook",
        "memory",
        "tool",
        "retention",
        "procedural",
        "conversation_history",
    }
)
type CellKind = Literal[
    "chunk",
    "concept",
    "fact",
    "preference",
    "config",
    "document",
    "documentation",
    "entity",
    "summary",
]
_CELL_KINDS: dict[str, CellKind] = {
    "chunk": "chunk",
    "concept": "concept",
    "fact": "fact",
    "preference": "preference",
    "config": "config",
    "document": "document",
    "documentation": "documentation",
    "entity": "entity",
    "summary": "summary",
}
CELL_KINDS = frozenset(_CELL_KINDS)


def validate_cell_visibility(value: str) -> CellVisibility:
    """Return the canonical persisted visibility or reject an unknown value."""
    visibility = _CELL_VISIBILITIES.get(value)
    if visibility is None:
        allowed = ", ".join(sorted(CELL_VISIBILITIES))
        raise ValueError(f"invalid cell visibility {value!r}; allowed: {allowed}")
    return visibility


def validate_cell_kind(value: str) -> CellKind:
    """Return one canonical cell kind or reject an unknown persisted value."""
    kind = _CELL_KINDS.get(value)
    if kind is None:
        allowed = ", ".join(sorted(CELL_KINDS))
        raise ValueError(f"invalid cell kind {value!r}; allowed: {allowed}")
    return kind


def validate_ltree_scope_path(value: str) -> str:
    """Return an ltree-compatible scope path or reject its wire shape."""
    if _SCOPE_PATH_PATTERN.fullmatch(value) is None:
        raise ValueError("scope path must contain ltree-compatible labels")
    return value


def terminal_project_scope_path(*, tenant_id: str, project_id: str) -> ScopePath:
    """Derive the immutable ltree project root for a terminal execution trace.

    The encoded labels preserve the separate tenant and project identities even
    when either canonical identifier contains characters that ltree forbids.
    This scope intentionally carries no graph, node, manifest, or caller
    retrieval authority.
    """
    if not tenant_id or len(tenant_id) > 128:
        raise ValueError("terminal scope tenant_id must be 1..128 characters")
    if not project_id or len(project_id) > 128:
        raise ValueError("terminal scope project_id must be 1..128 characters")

    def _label(prefix: str, value: str) -> str:
        encoded = b32encode(value.encode("utf-8")).decode("ascii").rstrip("=")
        return f"{prefix}_{encoded}"

    path = f"{_label('tenant', tenant_id)}.{_label('project', project_id)}"
    if len(path) > 512:
        raise ValueError("terminal scope path exceeds 512 characters")
    return validate_ltree_scope_path(path)


type ScopePath = Annotated[
    str,
    StringConstraints(min_length=1, max_length=512),
    AfterValidator(validate_ltree_scope_path),
]
type BoundedSourceType = Annotated[
    str,
    StringConstraints(min_length=1, max_length=128),
]
type SourceType = BoundedSourceType


def validate_source_type(value: str) -> SourceType:
    """Return a bounded persisted source type without read-time coercion."""
    if not value or len(value) > 128:
        raise ValueError("source type must be a non-empty string of at most 128 characters")
    return value


class SearchScope(StrictPayloadModel):
    """One explicit tenant, exact-path, or descendant search scope."""

    model_config = ConfigDict(frozen=True)

    mode: Literal["tenant", "exact", "descendants"]
    path: ScopePath | None = None
    max_depth: int | None = Field(default=None, ge=1, le=SEARCH_SCOPE_MAX_DEPTH)

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        """Reject every ambiguous path/depth combination."""
        valid = (
            (self.mode == "tenant" and self.path is None and self.max_depth is None)
            or (self.mode == "exact" and self.path is not None and self.max_depth is None)
            or (self.mode == "descendants" and self.path is not None and self.max_depth is not None)
        )
        if not valid:
            raise ValueError("invalid SearchScope field combination")
        return self


class SearchCellsMetadataFilter(StrictPayloadModel):
    """Optional bounded metadata predicates for canonical retrieval."""

    service: str | None = Field(default=None, min_length=1, max_length=256)
    source_key_prefix: str | None = Field(default=None, min_length=1, max_length=2048)


class SearchCell(StrictPayloadModel):
    """One validated cell returned by the canonical SearchCells stream."""

    id: str = Field(min_length=1, max_length=256)
    tenant_id: str = Field(min_length=1, max_length=128)
    cell_kind: CellKind
    content: str
    score: float = Field(ge=0.0)
    vector_score: float | None = None
    text_score: float | None = None
    source_type: SourceType
    source_ref: str | None = Field(default=None, max_length=2048)
    scope_path: ScopePath | None = None
    content_hash: str | None = Field(default=None, max_length=256)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visibility: CellVisibility = "tenant"
    metadata: JsonDict = Field(default_factory=dict)


class SearchCellsRequest(StrictPayloadModel):
    """Canonical unversioned SearchCells request payload."""

    tenant_id: str = Field(min_length=1, max_length=128)
    query_text: str = Field(min_length=1, max_length=8192)
    scope: SearchScope
    cell_kinds: tuple[CellKind, ...] = Field(default=(), max_length=len(CELL_KINDS))
    source_types: tuple[SourceType, ...] = Field(default=(), max_length=32)
    metadata_filter: SearchCellsMetadataFilter = Field(default_factory=SearchCellsMetadataFilter)
    limit: int = Field(default=10, ge=1, le=100)
    retrieval_strategy: Literal["keyword", "semantic"] = "semantic"

    @model_validator(mode="after")
    def validate_filters(self) -> Self:
        """Reject duplicate kinds; an empty tuple explicitly means every kind."""
        if len(set(self.cell_kinds)) != len(self.cell_kinds):
            raise ValueError("cell_kinds must not contain duplicates")
        return self


class SearchCellsSummary(StrictPayloadModel):
    """Terminal SearchCells stream decision."""

    decision: Literal["applied", "gate_off"]
    effective_scope: SearchScope | None = None
    ranking_mode: Literal["semantic", "lexical"] | None = None
    degraded_reason: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        """Require an effective scope exactly when retrieval was applied."""
        if (self.decision == "applied") != (self.effective_scope is not None):
            raise ValueError("applied requires effective_scope; gate_off forbids it")
        if self.decision == "gate_off" and (self.ranking_mode is not None or self.degraded_reason is not None):
            raise ValueError("gate_off forbids ranking metadata")
        if self.decision == "applied" and self.ranking_mode is None:
            self.ranking_mode = "semantic"
        if self.ranking_mode == "semantic" and self.degraded_reason is not None:
            raise ValueError("semantic ranking forbids degraded_reason")
        if self.ranking_mode == "lexical" and self.degraded_reason is None:
            raise ValueError("lexical ranking requires degraded_reason")
        return self


class SearchCellsCellItem(StrictPayloadModel):
    """Discriminated cell stream item."""

    kind: Literal["cell"] = "cell"
    cell: SearchCell


class SearchCellsSummaryItem(StrictPayloadModel):
    """Discriminated terminal summary stream item."""

    kind: Literal["summary"] = "summary"
    summary: SearchCellsSummary


type SearchCellsItem = Annotated[
    SearchCellsCellItem | SearchCellsSummaryItem,
    Field(discriminator="kind"),
]


class SearchCellsGateOffError(Exception):
    """Raised when a caller requires applied retrieval from a gate-off result."""

    fault_class = "policy_fault"


class SearchCellsResult(StrictPayloadModel):
    """Validated aggregate produced only after stream EOF."""

    cells: tuple[SearchCell, ...]
    summary: SearchCellsSummary

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        """Forbid cell data when the terminal decision is gate-off."""
        if self.summary.decision == "gate_off" and self.cells:
            raise ValueError("gate_off result cannot contain cells")
        return self

    def require_applied(self) -> tuple[SearchCell, ...]:
        """Return cells only when the terminal decision explicitly applied search."""
        if self.summary.decision != "applied":
            raise SearchCellsGateOffError("search_cells_gate_off")
        return self.cells


class SearchCellsProtocolError(Exception):
    """Stable ordered set of fail-closed SearchCells stream protocol errors."""

    def __init__(self, codes: tuple[str, ...]) -> None:
        self.codes = codes
        super().__init__(",".join(codes))


__all__ = [
    "BoundedSourceType",
    "CELL_KINDS",
    "SOURCE_TYPES",
    "CELL_VISIBILITIES",
    "CellKind",
    "CellVisibility",
    "SEARCH_SCOPE_MAX_DEPTH",
    "RetrievalStrategy",
    "ScopePath",
    "SearchCell",
    "SearchCellsCellItem",
    "SearchCellsGateOffError",
    "SearchCellsItem",
    "SearchCellsMetadataFilter",
    "SearchCellsProtocolError",
    "SearchCellsRequest",
    "SearchCellsResult",
    "SearchCellsSummary",
    "SearchCellsSummaryItem",
    "SearchScope",
    "SourceType",
    "terminal_project_scope_path",
    "validate_ltree_scope_path",
    "validate_cell_kind",
    "validate_cell_visibility",
    "validate_source_type",
]
