"""Closed Router-local values used while consolidating Brain-selected sources."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engrams import EngramKind
from pydantic import BaseModel, ConfigDict, Field

EngramAudience = ProjectEngramAudience | TenantEngramAudience


class EngramConsolidationRequest(BaseModel):
    """Router-local trigger contract, restricted to Project and Tenant scopes."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    operation_id: UUID
    audience: EngramAudience


class EngramOperationRef(BaseModel):
    """Router-local status reference with the same closed audience boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    kind: Literal["operation"]
    operation_id: UUID
    audience: EngramAudience


class GeneratedEngram(BaseModel):
    """The only model output shape admitted to the Brain commit boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    markdown: str = Field(min_length=1)
    kind: EngramKind
    linked_cell_aliases: tuple[str, ...] = Field(min_length=1, max_length=64)
    evidence_aliases: tuple[str, ...] = Field(min_length=1, max_length=64)
    submitted_confidence: float = Field(ge=0.0, le=1.0)


class EngramConsolidationResult(BaseModel):
    """Router-local outcome projection of the Brain-owned operation receipt."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    state: Literal["committed", "no_change", "failed"]
    operation_id: UUID
    engram_id: UUID | None = None
    reason: str | None = None


__all__ = (
    "EngramAudience",
    "EngramConsolidationRequest",
    "EngramConsolidationResult",
    "EngramOperationRef",
    "GeneratedEngram",
)
