"""Closed Brain-owned Curator outcome records for consolidation runs."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from .sdk.types import StrictPayloadModel

ConsolidationCurationState = Literal[
    "started",
    "written",
    "no_change",
    "review_required",
    "failed",
]
_CURATION_TERMINAL_STATES: tuple[ConsolidationCurationState, ...] = (
    "written",
    "no_change",
    "review_required",
    "failed",
)


class ConsolidationCurationLifecycle(StrictPayloadModel):
    """Brain-owned Curator lifecycle with only redacted terminal outcomes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: UUID
    states: tuple[ConsolidationCurationState, ...] = Field(min_length=1, max_length=2)
    udb_case_id: UUID | None = None

    @model_validator(mode="after")
    def _validate_progression(self) -> "ConsolidationCurationLifecycle":
        """Keep curation state closed and append-only without drafting a journal."""
        terminal = self.states[-1]
        if self.states != ("started",) and (
            len(self.states) != 2 or self.states[0] != "started" or terminal not in _CURATION_TERMINAL_STATES
        ):
            raise ValueError("consolidation curation states must advance monotonically")
        if terminal != "failed" and self.udb_case_id is not None:
            raise ValueError("non-failed consolidation curation cannot carry a failure receipt")
        return self

    def finish(
        self,
        state: Literal["written", "no_change", "review_required", "failed"],
        *,
        udb_case_id: UUID | None = None,
    ) -> "ConsolidationCurationLifecycle":
        """Append one terminal Curator outcome to a started lifecycle."""
        if self.states != ("started",):
            raise ValueError("consolidation curation is not running")
        if state not in _CURATION_TERMINAL_STATES:
            raise ValueError("consolidation curation state is not closed")
        return ConsolidationCurationLifecycle.model_validate(
            {**self.model_dump(mode="python"), "states": ("started", state), "udb_case_id": udb_case_id}
        )


__all__ = ("ConsolidationCurationLifecycle", "ConsolidationCurationState")
