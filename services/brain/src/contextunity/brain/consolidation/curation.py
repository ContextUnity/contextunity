"""Brain's single Curator invocation after verified Worker fan-in."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from contextunity.core.consolidation import (
    ConsolidationDraft,
    ConsolidationEngramRef,
    ConsolidationJob,
    ConsolidationProjectionResult,
    ConsolidationRun,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramEvidenceSnapshotPin,
    EngramEvidenceUuidRef,
)
from contextunity.core.exceptions import SecurityError

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.curation_commit import ConsolidationFaultContext
from contextunity.brain.engrams.curator import EngramCurator
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject

from .claim_lease import ConsolidationClaimLeaseLost
from .models import StoredConsolidationRun
from .transitions import ConsolidationRunTransitions


class ConsolidationCurationExecutor:
    """Persist every curation lifecycle boundary around Brain's sole Curator call."""

    def __init__(self, *, curator: EngramCurator, transitions: ConsolidationRunTransitions) -> None:
        self._curator = curator
        self._transitions = transitions

    async def curate(
        self,
        *,
        subject: EngramVerifiedSubject,
        record: StoredConsolidationRun,
        job: ConsolidationJob,
        draft: ConsolidationDraft,
        worker_workflow_id: str,
        worker_run_id: str | None,
        dispatch_claim_id: UUID | None,
    ) -> ConsolidationRun:
        """Commit an eligible draft or persist its redacted, monotonic terminal outcome."""
        snapshot = job.snapshot
        if snapshot is None:
            return await self._transitions.actionable_failure(
                record, reason="worker_draft_invalid", dispatch_claim_id=dispatch_claim_id
            )
        linked_cell_ids = tuple(
            ref.id
            for ref in record.request.evidence_refs
            if isinstance(ref, EngramEvidenceUuidRef) and ref.kind == "brain_cell"
        )
        if not linked_cell_ids:
            return await self._transitions.persist(
                record,
                status="no_change",
                reason="no_cell_anchor",
                awaiting_resume=False,
                dispatch_claim_id=dispatch_claim_id,
            )
        curating = await self._transitions.persist_curation_started(
            record, dispatch_claim_id=dispatch_claim_id
        )
        if curating is None:
            return await self._transitions.actionable_failure(
                record, reason="curation_lifecycle_invalid", dispatch_claim_id=dispatch_claim_id
            )
        record = curating
        command = EngramCommand(
            operation_id=record.request.operation_id,
            markdown=draft.markdown,
            kind=record.request.kind,
            linked_cell_ids=linked_cell_ids,
            evidence_refs=record.request.evidence_refs,
            submitted_confidence=record.request.submitted_confidence,
            target_scope=record.request.scope,
            expected_evidence_pins=tuple(
                EngramEvidenceSnapshotPin(
                    evidence_ref=entry.evidence_ref, source_hash=entry.source_hash
                )
                for entry in snapshot.entries
            ),
        )
        if dispatch_claim_id is None:
            return await self._transitions.current_run(record)
        try:
            outcome = await self._transitions.execute_with_live_claim(
                record,
                claim_id=dispatch_claim_id,
                operation=lambda: self._curator.curate_engram_candidate_with_outcome(
                    subject=subject,
                    tenant_id=record.tenant_id,
                    user_id=record.user_id,
                    project_id=record.project_id,
                    command=command,
                    consolidation_fault_context=ConsolidationFaultContext(run_id=record.run.run_id),
                ),
            )
        except ConsolidationClaimLeaseLost:
            return await self._transitions.current_run(record)
        except BrainValidationError:
            return await self._persist_curation_terminal(
                record,
                status="review_required",
                reason="curation_rejected",
                state="review_required",
                dispatch_claim_id=dispatch_claim_id,
            )
        except SecurityError:
            return await self._persist_curation_terminal(
                record,
                status="failed",
                reason="curation_not_authorized",
                state="failed",
                dispatch_claim_id=dispatch_claim_id,
            )
        except Exception:
            return await self._transitions.actionable_failure(
                record, reason="curation_unavailable", dispatch_claim_id=dispatch_claim_id
            )
        engram = ConsolidationEngramRef(
            engram_id=outcome.record.engram_id,
            revision=outcome.record.revision,
            source_hash=outcome.record.source_hash,
            content_hash=outcome.record.content_hash,
        )
        if not outcome.record.eligibility.eligible:
            return await self._persist_curation_terminal(
                record,
                status="review_required",
                reason="curation_review_required",
                state="review_required",
                dispatch_claim_id=dispatch_claim_id,
            )
        projection = (
            None
            if outcome.projection is None
            else ConsolidationProjectionResult(
                parent=engram,
                status=outcome.projection.status,
                pin_state=outcome.projection.pin_state,
            )
        )
        return await self._transitions.persist(
            record,
            status="projection_failed" if outcome.projection_error is not None else "committed",
            reason="projection_failed" if outcome.projection_error is not None else None,
            awaiting_resume=False,
            worker_workflow_id=worker_workflow_id,
            worker_run_id=worker_run_id,
            engram=engram,
            projection=projection,
            udb_case_id=outcome.consolidation_case_id,
            lifecycle=self._transitions.finish_curation_lifecycle(record.run.lifecycle, "written"),
            dispatch_claim_id=dispatch_claim_id,
        )

    async def _persist_curation_terminal(
        self,
        record: StoredConsolidationRun,
        *,
        status: str,
        reason: str,
        state: Literal["review_required", "failed"],
        dispatch_claim_id: UUID | None,
    ) -> ConsolidationRun:
        """Finish an already-recorded Curator activity with a closed outcome."""
        return await self._transitions.persist(
            record,
            status=status,
            reason=reason,
            awaiting_resume=False,
            lifecycle=self._transitions.finish_curation_lifecycle(record.run.lifecycle, state),
            dispatch_claim_id=dispatch_claim_id,
        )


__all__ = ("ConsolidationCurationExecutor",)
