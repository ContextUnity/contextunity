"""Canonical unversioned SearchCells contract."""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import JsonDict
from pydantic import AfterValidator, Field, StringConstraints, model_validator

SEARCH_SCOPE_MAX_DEPTH = 64
_SCOPE_PATH_PATTERN = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*$")


def validate_ltree_scope_path(value: str) -> str:
    """Return an ltree-compatible scope path or reject its wire shape."""
    if _SCOPE_PATH_PATTERN.fullmatch(value) is None:
        raise ValueError("scope path must contain ltree-compatible labels")
    return value


type ScopePath = Annotated[
    str,
    StringConstraints(min_length=1, max_length=512),
    AfterValidator(validate_ltree_scope_path),
]
type BoundedSourceType = Annotated[
    str,
    StringConstraints(min_length=1, max_length=128),
]


class SearchScope(StrictPayloadModel):
    """One explicit tenant, exact-path, or descendant search scope."""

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
    doc_type: str | None = Field(default=None, min_length=1, max_length=256)


class SearchCell(StrictPayloadModel):
    """One validated cell returned by the canonical SearchCells stream."""

    id: str = Field(min_length=1, max_length=256)
    tenant_id: str = Field(min_length=1, max_length=128)
    cell_kind: str = Field(min_length=1, max_length=128)
    content: str
    score: float = Field(ge=0.0)
    vector_score: float | None = None
    text_score: float | None = None
    source_type: BoundedSourceType
    source_ref: str | None = Field(default=None, max_length=2048)
    scope_path: ScopePath | None = None
    content_hash: str | None = Field(default=None, max_length=256)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visibility: Literal["private", "tenant", "public"] = "tenant"
    metadata: JsonDict = Field(default_factory=dict)


class SearchCellsRequest(StrictPayloadModel):
    """Canonical unversioned SearchCells request payload."""

    tenant_id: str = Field(min_length=1, max_length=128)
    query_text: str = Field(min_length=1, max_length=8192)
    scope: SearchScope
    source_types: tuple[BoundedSourceType, ...] = Field(default=(), max_length=32)
    metadata_filter: SearchCellsMetadataFilter = Field(default_factory=SearchCellsMetadataFilter)
    limit: int = Field(default=10, ge=1, le=100)


class SearchCellsSummary(StrictPayloadModel):
    """Terminal SearchCells stream decision."""

    decision: Literal["applied", "gate_off"]
    effective_scope: SearchScope | None = None

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        """Require an effective scope exactly when retrieval was applied."""
        if (self.decision == "applied") != (self.effective_scope is not None):
            raise ValueError("applied requires effective_scope; gate_off forbids it")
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
    "SEARCH_SCOPE_MAX_DEPTH",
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
    "validate_ltree_scope_path",
]
