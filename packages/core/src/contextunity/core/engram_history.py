"""Strict immutable lifecycle-history receipt for curated Engrams."""

from __future__ import annotations

from typing import Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from .engram_states import EngramGovernanceState, EngramMaterializationState
from .sdk.types import StrictPayloadModel


class EngramHistoryEntry(StrictPayloadModel):
    """Metadata-only internal lifecycle transition for one Engram aggregate."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engram_id: UUID
    aggregate_revision: int = Field(ge=1)
    transition: Literal["create", "archive", "reject", "supersede"]
    previous_aggregate_revision: int | None = Field(default=None, ge=1)
    previous_materialization_state: EngramMaterializationState | None = None
    previous_governance_state: EngramGovernanceState | None = None
    materialization_state: EngramMaterializationState
    governance_state: EngramGovernanceState
    successor_engram_id: UUID | None = None
    operation_id: UUID
    request_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_transition(self) -> Self:
        """Keep creation synthesis and aggregate transitions structurally distinct."""
        previous_fields = (
            self.previous_aggregate_revision,
            self.previous_materialization_state,
            self.previous_governance_state,
        )
        if self.transition == "create":
            if any(field is not None for field in previous_fields) or self.successor_engram_id is not None:
                raise ValueError("Engram creation history cannot have a predecessor or successor")
            return self
        if (
            any(field is None for field in previous_fields)
            or self.previous_aggregate_revision != self.aggregate_revision - 1
        ):
            raise ValueError("Engram transition history must advance one aggregate revision")
        if (self.transition == "supersede") != (self.successor_engram_id is not None):
            raise ValueError("only supersession history can link a successor")
        return self


__all__ = ("EngramHistoryEntry",)
