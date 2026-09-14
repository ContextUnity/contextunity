"""Private owner-bound records for immutable consolidation evidence snapshots."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.consolidation import ConsolidationEvidenceSnapshot

from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError


@dataclass(frozen=True)
class StoredConsolidationEvidenceSnapshot:
    """One Brain-owned analysis capability stored against an exact run owner."""

    tenant_id: str
    user_id: str
    project_id: str
    request_digest: str
    snapshot: ConsolidationEvidenceSnapshot

    def __post_init__(self) -> None:
        """Reject scalar storage identities that diverge from the closed snapshot."""
        if not self.tenant_id or not self.user_id or not self.project_id:
            raise BrainValidationError("consolidation snapshot requires verified owner row keys")
        if (
            self.snapshot.tenant_id != self.tenant_id
            or self.snapshot.project_id != self.project_id
            or self.snapshot.request_digest != self.request_digest
        ):
            raise BrainValidationError(
                "consolidation snapshot identity does not match its owner row"
            )

    @classmethod
    def for_run(
        cls,
        *,
        run: StoredConsolidationRun,
        snapshot: ConsolidationEvidenceSnapshot,
    ) -> "StoredConsolidationEvidenceSnapshot":
        """Bind a validated snapshot to the verified owner of one durable run."""
        record = cls(
            tenant_id=run.tenant_id,
            user_id=run.user_id,
            project_id=run.project_id,
            request_digest=run.run.request_digest,
            snapshot=snapshot,
        )
        if snapshot.run_id != run.run.run_id:
            raise BrainValidationError("consolidation snapshot run does not match its durable run")
        return record


__all__ = ("StoredConsolidationEvidenceSnapshot",)
