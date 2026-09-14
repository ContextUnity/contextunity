"""Private durable envelope for one public consolidation run."""

from __future__ import annotations

from dataclasses import dataclass, replace

from contextunity.core.consolidation import ConsolidationRequest, ConsolidationRun

from contextunity.brain.core.exceptions import BrainValidationError


@dataclass(frozen=True)
class StoredConsolidationRun:
    """Owner-bound request retained by Brain; Worker never owns this ledger."""

    tenant_id: str
    user_id: str
    project_id: str
    request: ConsolidationRequest
    run: ConsolidationRun

    def __post_init__(self) -> None:
        if not self.tenant_id or not self.user_id or not self.project_id:
            raise BrainValidationError("consolidation run requires verified owner row keys")
        if self.run.operation_id != self.request.operation_id:
            raise BrainValidationError("consolidation run operation does not match its request")
        if self.run.request_digest != self.request.canonical_digest():
            raise BrainValidationError("consolidation run digest does not match its request")
        if self.run.scope != self.request.scope:
            raise BrainValidationError("consolidation run scope does not match its request")
        lifecycle = self.run.lifecycle
        if lifecycle is not None and (lifecycle.tenant_id, lifecycle.project_id) != (
            self.tenant_id,
            self.project_id,
        ):
            raise BrainValidationError("consolidation lifecycle does not match its durable owner")

    def with_run(self, run: ConsolidationRun) -> "StoredConsolidationRun":
        """Return the same owner/request envelope with a validated new public state."""
        previous_lifecycle = self.run.lifecycle
        if previous_lifecycle is not None and (
            run.lifecycle is None or not run.lifecycle.is_successor_of(previous_lifecycle)
        ):
            raise BrainValidationError(
                "consolidation lifecycle cannot discard or rewrite a durable receipt"
            )
        return replace(self, run=run)


__all__ = ("StoredConsolidationRun",)
