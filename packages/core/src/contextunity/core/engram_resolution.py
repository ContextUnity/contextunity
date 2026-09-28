"""Closed public resolver contract for Engrams reached by graph evidence."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from contextunity.core.cell_edges import CellEdgeRevisionRef
from contextunity.core.engrams import EngramEligibilityDecision
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import CellVisibility, SearchScope
from pydantic import ConfigDict, Field, StringConstraints, model_validator

from .engram_audience import EngramAudience

RESOLVE_ENGRAMS_MAX_EVIDENCE_REFS = 64
RESOLVE_ENGRAMS_MAX_RESULTS = 100
_SHA256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class BrainCellResolutionRef(StrictPayloadModel):
    """One canonical BrainCell identity accepted by the reverse resolver."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["brain_cell"] = Field(default="brain_cell", max_length=32)
    id: UUID


type EngramResolutionRef = BrainCellResolutionRef | CellEdgeRevisionRef


class ResolveEngramsByEvidenceRefsRequest(StrictPayloadModel):
    """Bounded, tenant-free request for active Engrams matching exact evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_refs: tuple[BrainCellResolutionRef | CellEdgeRevisionRef, ...] = Field(
        min_length=1,
        max_length=RESOLVE_ENGRAMS_MAX_EVIDENCE_REFS,
    )
    scope: SearchScope
    audience: EngramAudience | None = None
    limit: int = Field(default=RESOLVE_ENGRAMS_MAX_RESULTS, ge=1, le=RESOLVE_ENGRAMS_MAX_RESULTS)

    @model_validator(mode="after")
    def _unique_refs(self) -> "ResolveEngramsByEvidenceRefsRequest":
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("evidence refs must be unique")
        return self


class ResolveEngramsByEvidenceRefsMatch(StrictPayloadModel):
    """One active Engram and the immutable evidence reference that reached it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    revision: int = Field(ge=1)
    matched_ref: EngramResolutionRef
    lifecycle: Literal["active"]
    eligibility: EngramEligibilityDecision
    source_hash: _SHA256
    visibility: CellVisibility


class ResolveEngramsByEvidenceRefsResult(StrictPayloadModel):
    """Closed deterministic result from one bounded reverse-index lookup."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    matches: tuple[ResolveEngramsByEvidenceRefsMatch, ...] = Field(
        default=(),
        min_length=0,
        max_length=RESOLVE_ENGRAMS_MAX_RESULTS,
    )


def encode_resolve_engrams_by_evidence_refs_request(
    request: ResolveEngramsByEvidenceRefsRequest,
) -> dict[str, object]:
    """Encode the strict public request for the ContextUnit payload layer."""
    return request.model_dump(
        mode="json",
        exclude={"audience"} if request.audience is None else None,
    )


def decode_resolve_engrams_by_evidence_refs_request(
    payload: object,
) -> ResolveEngramsByEvidenceRefsRequest:
    """Decode one untrusted ContextUnit payload before Brain authorization."""
    return ResolveEngramsByEvidenceRefsRequest.model_validate(payload)


def encode_resolve_engrams_by_evidence_refs_result(
    result: ResolveEngramsByEvidenceRefsResult,
) -> dict[str, object]:
    """Encode the closed resolver result for the ContextUnit payload layer."""
    return result.model_dump(mode="json")


def decode_resolve_engrams_by_evidence_refs_result(
    payload: object,
) -> ResolveEngramsByEvidenceRefsResult:
    """Decode the closed resolver result returned by Brain."""
    return ResolveEngramsByEvidenceRefsResult.model_validate(payload)


__all__ = (
    "BrainCellResolutionRef",
    "EngramResolutionRef",
    "RESOLVE_ENGRAMS_MAX_EVIDENCE_REFS",
    "RESOLVE_ENGRAMS_MAX_RESULTS",
    "ResolveEngramsByEvidenceRefsMatch",
    "ResolveEngramsByEvidenceRefsRequest",
    "ResolveEngramsByEvidenceRefsResult",
    "decode_resolve_engrams_by_evidence_refs_request",
    "decode_resolve_engrams_by_evidence_refs_result",
    "encode_resolve_engrams_by_evidence_refs_request",
    "encode_resolve_engrams_by_evidence_refs_result",
)
