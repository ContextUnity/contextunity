"""Strict request contracts for pinned Engram View reads."""

from __future__ import annotations

from uuid import UUID

from pydantic import ConfigDict, Field, StrictInt

from .engram_audience import EngramAudience
from .engrams import EngramEvidenceRef
from .sdk.types import StrictPayloadModel
from .search_cells import SearchScope
from .types import ContextUnitPayload

ENGRAM_VIEW_MAX_CELLS = 128


class EngramViewRequest(StrictPayloadModel):
    """Required authorization and freshness pins for all view reads."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    scope: SearchScope
    audience: EngramAudience | None = None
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


def encode_engram_view_request(request: EngramViewRequest) -> ContextUnitPayload:
    """Encode the common pinned read contract without changing User v1 payloads."""
    return request.model_dump(
        mode="json",
        exclude={"audience"} if request.audience is None else None,
    )


def decode_engram_view_request(payload: ContextUnitPayload) -> EngramViewRequest:
    """Decode a strict common pinned read contract."""
    return EngramViewRequest.model_validate(payload)


__all__ = (
    "ENGRAM_VIEW_MAX_CELLS",
    "EngramViewRequest",
    "ExpandEngramViewRequest",
    "FocusEngramViewRequest",
    "GetEngramViewCellsRequest",
    "decode_engram_view_request",
    "encode_engram_view_request",
)
