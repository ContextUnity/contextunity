"""Closed wire contracts for bounded graph-first context retrieval."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from contextunity.core.engram_audience import EngramAudience
from contextunity.core.engram_view import ENGRAM_VIEW_MAX_LINES, EngramViewLine
from contextunity.core.sdk.types import (
    GraphFirstRetrievalExplanationWire,
    StrictPayloadModel,
)
from contextunity.core.search_cells import SearchCellsGateOffError, SearchScope
from contextunity.core.types import ContextUnitPayload, JsonValue, is_json_dict
from pydantic import ConfigDict, Field, StrictBool, StrictInt, StringConstraints, model_validator

RETRIEVE_CONTEXT_MAX_KEYWORD_CELLS = 100
RETRIEVE_CONTEXT_MAX_SEMANTIC_CELLS = 100
RETRIEVE_CONTEXT_MAX_ENGRAMS = 50
RETRIEVE_CONTEXT_MAX_GRAPH_HOPS = 5
RETRIEVE_CONTEXT_MAX_FACTS = 100
RETRIEVE_CONTEXT_MAX_RRF_K = 1_000
RETRIEVE_CONTEXT_MAX_BYTES = 65_536
RETRIEVE_CONTEXT_MAX_QUERY_CHARS = 8_192

_QueryText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=RETRIEVE_CONTEXT_MAX_QUERY_CHARS),
]
_SHA256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class RetrieveContextBudget(StrictPayloadModel):
    """Closed caller-selected limits for one retrieval request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_keyword_cells: StrictInt = Field(default=50, ge=1, le=RETRIEVE_CONTEXT_MAX_KEYWORD_CELLS)
    max_semantic_cells: StrictInt = Field(default=20, ge=0, le=RETRIEVE_CONTEXT_MAX_SEMANTIC_CELLS)
    max_engrams: StrictInt = Field(default=5, ge=1, le=RETRIEVE_CONTEXT_MAX_ENGRAMS)
    max_graph_hops: StrictInt = Field(default=3, ge=1, le=RETRIEVE_CONTEXT_MAX_GRAPH_HOPS)
    max_facts: StrictInt = Field(default=20, ge=1, le=RETRIEVE_CONTEXT_MAX_FACTS)
    rrf_enabled: StrictBool = False
    rrf_k: StrictInt = Field(default=60, ge=1, le=RETRIEVE_CONTEXT_MAX_RRF_K)
    max_context_bytes: StrictInt = Field(default=65_536, ge=1_024, le=RETRIEVE_CONTEXT_MAX_BYTES)


class RetrieveContextRequest(StrictPayloadModel):
    """Tenant-free retrieval request; identity comes from verified metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    query_text: _QueryText
    scope: SearchScope
    budget: RetrieveContextBudget
    audience: EngramAudience | None = None

    @model_validator(mode="before")
    @classmethod
    def _strict_input_scalars(cls, payload: object) -> object:
        if is_json_dict(payload):
            query_text = payload.get("query_text")
            if isinstance(query_text, str) and len(query_text) > RETRIEVE_CONTEXT_MAX_QUERY_CHARS:
                raise ValueError("query_text exceeds the raw character bound")
            scope = payload.get("scope")
            if is_json_dict(scope):
                depth = scope.get("max_depth")
                if depth is not None and (isinstance(depth, bool) or not isinstance(depth, int)):
                    raise ValueError("scope max_depth must be an integer")
        return payload


class _ContextItemBase(StrictPayloadModel):
    """Identity and parent pins common to every returned context item."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    revision: StrictInt = Field(ge=1)
    source_hash: _SHA256
    parent_content_hash: _SHA256


class ViewContextItem(_ContextItemBase):
    """One parent-pinned view with unique addressable summary lines."""

    kind: Literal["view"]
    view_content_hash: _SHA256
    lines: tuple[EngramViewLine, ...] = Field(min_length=1, max_length=ENGRAM_VIEW_MAX_LINES)

    @model_validator(mode="after")
    def _unique_line_ids(self) -> ViewContextItem:
        if len({line.line_id for line in self.lines}) != len(self.lines):
            raise ValueError("view context lines must have unique line IDs")
        return self


class MarkdownContextItem(_ContextItemBase):
    """One canonical Markdown item returned with its immutable source pins."""

    kind: Literal["markdown"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=65_536)]


type RetrieveContextItem = Annotated[
    ViewContextItem | MarkdownContextItem,
    Field(discriminator="kind"),
]


class FactProjection(StrictPayloadModel):
    """One bounded fact projection included with retrieved context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(min_length=1, max_length=256)
    value: str = Field(max_length=4_096)


class RetrieveContextExplanation(GraphFirstRetrievalExplanationWire):
    """Graph-first result explanation with a strict ContextUnit count field."""

    matched_ref_count: StrictInt = Field(ge=0, le=100)


class RetrieveContextResult(StrictPayloadModel):
    """Closed retrieval decision, context items, facts, and explanation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: Literal["applied", "gate_off"]
    items: tuple[RetrieveContextItem, ...] = Field(max_length=RETRIEVE_CONTEXT_MAX_ENGRAMS)
    facts: tuple[FactProjection, ...] = Field(max_length=RETRIEVE_CONTEXT_MAX_FACTS)
    explanation: RetrieveContextExplanation

    @model_validator(mode="after")
    def _unique_fact_keys(self) -> RetrieveContextResult:
        keys = tuple(fact.key for fact in self.facts)
        if len(set(keys)) != len(keys):
            raise ValueError("fact projection keys must be unique")
        engram_ids = tuple(item.engram_id for item in self.items)
        if len(set(engram_ids)) != len(engram_ids):
            raise ValueError("context item Engram IDs must be unique")
        if self.decision == "gate_off" and (self.items or self.facts):
            raise ValueError("gate-off results must not contain items or facts")
        return self

    def require_applied(self) -> RetrieveContextResult:
        """Return this result or raise the canonical SearchCells gate-off error."""
        if self.decision == "gate_off":
            raise SearchCellsGateOffError("search_cells_gate_off")
        return self


def encode_retrieve_context_request(request: RetrieveContextRequest) -> ContextUnitPayload:
    """Encode only the three public request fields for the ContextUnit payload."""
    scope: ContextUnitPayload = {"mode": request.scope.mode}
    if request.scope.path is not None:
        scope["path"] = request.scope.path
    if request.scope.max_depth is not None:
        scope["max_depth"] = request.scope.max_depth
    payload: ContextUnitPayload = {
        "query_text": request.query_text,
        "scope": scope,
        "budget": request.budget.model_dump(mode="json"),
    }
    if request.audience is not None:
        payload["audience"] = request.audience.model_dump(mode="json")
    return payload


def _normalize_struct_integer(value: JsonValue) -> JsonValue:
    """Restore integer-valued protobuf Struct numbers without widening JSON inputs."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _normalize_request_struct_numbers(payload: object) -> object:
    """Normalize only budget integers erased to floats by protobuf Struct."""
    if not is_json_dict(payload):
        return payload
    normalized = dict(payload)
    budget_value = normalized.get("budget")
    if is_json_dict(budget_value):
        budget = dict(budget_value)
        for field in (
            "max_keyword_cells",
            "max_semantic_cells",
            "max_engrams",
            "max_graph_hops",
            "max_facts",
            "rrf_k",
            "max_context_bytes",
        ):
            if field in budget:
                budget[field] = _normalize_struct_integer(budget[field])
        normalized["budget"] = budget
    scope_value = normalized.get("scope")
    if is_json_dict(scope_value) and "max_depth" in scope_value:
        scope = dict(scope_value)
        scope["max_depth"] = _normalize_struct_integer(scope["max_depth"])
        normalized["scope"] = scope
    return normalized


def _normalize_result_struct_numbers(payload: object) -> object:
    """Normalize integer-valued result fields erased by protobuf Struct."""
    if not is_json_dict(payload):
        return payload
    normalized = dict(payload)
    items_value = normalized.get("items")
    if isinstance(items_value, list):
        items: list[JsonValue] = []
        for item_value in items_value:
            if is_json_dict(item_value):
                item = dict(item_value)
                if "revision" in item:
                    item["revision"] = _normalize_struct_integer(item["revision"])
                items.append(item)
            else:
                items.append(item_value)
        normalized["items"] = items
    explanation_value = normalized.get("explanation")
    if is_json_dict(explanation_value):
        explanation = dict(explanation_value)
        if "matched_ref_count" in explanation:
            explanation["matched_ref_count"] = _normalize_struct_integer(explanation["matched_ref_count"])
        normalized["explanation"] = explanation
    return normalized


def decode_retrieve_context_request(payload: object) -> RetrieveContextRequest:
    """Validate one untrusted request payload before Brain applies it."""
    return RetrieveContextRequest.model_validate(_normalize_request_struct_numbers(payload))


def encode_retrieve_context_result(result: RetrieveContextResult) -> ContextUnitPayload:
    """Encode the closed result for the ContextUnit payload."""
    return result.model_dump(mode="json")


def decode_retrieve_context_result(payload: object) -> RetrieveContextResult:
    """Validate one result payload returned by Brain."""
    return RetrieveContextResult.model_validate(_normalize_result_struct_numbers(payload))


__all__ = [
    "FactProjection",
    "MarkdownContextItem",
    "RetrieveContextBudget",
    "RetrieveContextExplanation",
    "RetrieveContextItem",
    "RetrieveContextRequest",
    "RetrieveContextResult",
    "ViewContextItem",
    "decode_retrieve_context_request",
    "decode_retrieve_context_result",
    "encode_retrieve_context_request",
    "encode_retrieve_context_result",
]
