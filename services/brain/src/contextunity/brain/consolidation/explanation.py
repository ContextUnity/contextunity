"""Read the public, owner-fenced explanation for one consolidation run."""

from __future__ import annotations

from uuid import UUID

from contextunity.core.consolidation import ConsolidationRunExplanation

from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.contracts import BrainStorageProtocol


class ConsolidationRunExplanationMixin:
    """Provide the Coordinator status/explain read without sharing its write paths."""

    _storage: BrainStorageProtocol

    async def get(
        self,
        *,
        subject: EngramVerifiedSubject,
        run_id: UUID,
    ) -> ConsolidationRunExplanation | None:
        """Return an exact owner-bound run plus its only available resume action."""
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self._storage.get_consolidation_run(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            run_id=run_id,
        )
        if record is None:
            return None
        return ConsolidationRunExplanation(
            run=record.run,
            next_action="resume_start" if record.run.awaiting_resume else "none",
        )


__all__ = ("ConsolidationRunExplanationMixin",)
