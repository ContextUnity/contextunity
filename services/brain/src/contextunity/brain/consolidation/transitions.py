"""Brain-owned persistence transitions for one consolidation run."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Literal, TypeVar
from uuid import UUID

from contextunity.core.consolidation import (
    ConsolidationActivityFailure,
    ConsolidationEngramRef,
    ConsolidationProjectionResult,
    ConsolidationRun,
    ConsolidationRunLifecycle,
    ConsolidationWorkerResult,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.protocols.consolidation import ConsolidationRunStorageProtocol
from contextunity.brain.udb_reporter import BrainUdbReporter

from .claim_lease import execute_with_live_consolidation_claim
from .models import StoredConsolidationRun
from .trace import ConsolidationTraceRecorder

_Result = TypeVar("_Result")


class ConsolidationRunTransitions:
    """Advance Brain's ledger while preserving an active dispatch claim fence."""

    def __init__(
        self,
        *,
        storage: ConsolidationRunStorageProtocol,
        reporter: BrainUdbReporter | None,
        trace_recorder: ConsolidationTraceRecorder,
    ) -> None:
        self._storage = storage
        self._reporter = reporter
        self._trace_recorder = trace_recorder

    async def record_initial_terminal(self, record: StoredConsolidationRun) -> None:
        """Finalize the initial no-evidence terminal trace after its ledger insert."""
        if record.run.status == "no_change":
            await self._trace_recorder.record_terminal(record=record, run=record.run)

    async def execute_with_live_claim(
        self,
        record: StoredConsolidationRun,
        *,
        claim_id: UUID,
        operation: Callable[[], Awaitable[_Result]],
    ) -> _Result:
        """Keep one active private claim through a remote Worker or Curator operation."""
        return await execute_with_live_consolidation_claim(
            storage=self._storage,
            record=record,
            claim_id=claim_id,
            operation=operation,
        )

    async def current_run(self, record: StoredConsolidationRun) -> ConsolidationRun:
        """Re-read the exact durable run after a claim race or lost lease."""
        current = await self._storage.get_consolidation_run(
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            run_id=record.run.run_id,
        )
        return record.run if current is None else current.run

    async def actionable_failure(
        self,
        record: StoredConsolidationRun,
        *,
        reason: str,
        worker_workflow_id: str | None = None,
        worker_run_id: str | None = None,
        activity_failure: ConsolidationActivityFailure | None = None,
        dispatch_claim_id: UUID | None = None,
    ) -> ConsolidationRun:
        """Persist a redacted actionable fault without exposing Worker failure content."""
        udb_case_id = await self._report_fault(record.tenant_id, record.run.run_id)
        return await self.persist(
            record,
            status="failed",
            reason=reason,
            awaiting_resume=False,
            worker_workflow_id=worker_workflow_id,
            worker_run_id=worker_run_id,
            udb_case_id=udb_case_id,
            lifecycle=self._fail_active_activities(
                record.run.lifecycle, activity_failure, udb_case_id
            ),
            dispatch_claim_id=dispatch_claim_id,
        )

    async def persist_dispatch_started(
        self, record: StoredConsolidationRun, *, dispatch_claim_id: UUID
    ) -> StoredConsolidationRun | None:
        """Durably start planned Worker slots while retaining the dispatch lease."""
        try:
            lifecycle = self.start_dispatch_lifecycle(record)
        except BrainValidationError:
            return None
        run = await self.persist(
            record,
            status=record.run.status,
            reason=record.run.reason,
            awaiting_resume=record.run.awaiting_resume,
            lifecycle=lifecycle,
            dispatch_claim_id=dispatch_claim_id,
            release_dispatch_claim=False,
        )
        return record.with_run(run) if run.lifecycle == lifecycle else None

    async def persist_verified_fan_in(
        self,
        record: StoredConsolidationRun,
        result: ConsolidationWorkerResult,
        *,
        worker_workflow_id: str,
        worker_run_id: str | None,
        dispatch_claim_id: UUID | None,
    ) -> StoredConsolidationRun | None:
        """Durably append verified Worker fan-in before Brain invokes Curator."""
        try:
            lifecycle = self.complete_draft_lifecycle(record, result)
        except BrainValidationError:
            return None
        run = await self.persist(
            record,
            status="running",
            reason=None,
            awaiting_resume=False,
            worker_workflow_id=worker_workflow_id,
            worker_run_id=worker_run_id,
            lifecycle=lifecycle,
            dispatch_claim_id=dispatch_claim_id,
            release_dispatch_claim=False,
        )
        return record.with_run(run) if run.lifecycle == lifecycle else None

    async def persist_curation_started(
        self,
        record: StoredConsolidationRun,
        *,
        dispatch_claim_id: UUID | None,
    ) -> StoredConsolidationRun | None:
        """Durably record Brain's sole Curator call before it crosses the service boundary."""
        try:
            lifecycle = self.start_curation_lifecycle(record)
        except BrainValidationError:
            return None
        run = await self.persist(
            record,
            status="running",
            reason=None,
            awaiting_resume=False,
            lifecycle=lifecycle,
            dispatch_claim_id=dispatch_claim_id,
            release_dispatch_claim=False,
        )
        return record.with_run(run) if run.lifecycle == lifecycle else None

    async def persist_expected_no_change(
        self,
        record: StoredConsolidationRun,
        *,
        status: Literal["gate_off", "no_change"],
        reason: str,
        activity_reason: Literal["snapshot_unavailable", "worker_no_change", "gate_off"],
        dispatch_claim_id: UUID | None,
    ) -> ConsolidationRun:
        """Close every planned or started Worker slot for an expected no-output result."""
        return await self.persist(
            record,
            status=status,
            reason=reason,
            awaiting_resume=False,
            lifecycle=self.close_no_change_lifecycle(record, activity_reason),
            dispatch_claim_id=dispatch_claim_id,
        )

    @staticmethod
    def start_dispatch_lifecycle(record: StoredConsolidationRun) -> ConsolidationRunLifecycle:
        """Start every planned Worker slot before a claimed dispatch leaves Brain."""
        lifecycle = record.run.lifecycle
        if lifecycle is None:
            raise BrainValidationError("consolidation dispatch requires a planned lifecycle")
        try:
            for activity in lifecycle.activities:
                if activity.state == "planned":
                    lifecycle = lifecycle.start_activity(activity.slot_id)
        except ValueError as exc:
            raise BrainValidationError("consolidation dispatch lifecycle is invalid") from exc
        return lifecycle

    @staticmethod
    def complete_draft_lifecycle(
        record: StoredConsolidationRun, result: ConsolidationWorkerResult
    ) -> ConsolidationRunLifecycle:
        """Append every verified draft fan-in receipt without rewriting prior receipts."""
        lifecycle = record.run.lifecycle
        draft = result.draft
        if lifecycle is None or draft is None:
            raise BrainValidationError("consolidation Worker result lacks a planned lifecycle")
        try:
            for reference in draft.fan_in_refs:
                activity = lifecycle.activity(reference.slot_id)
                if activity.state == "started":
                    lifecycle = lifecycle.complete_activity(reference)
                elif activity.state != "completed" or activity.fan_in_ref != reference:
                    raise ValueError("consolidation Worker fan-in conflicts with the lifecycle")
        except ValueError as exc:
            raise BrainValidationError("consolidation Worker lifecycle is invalid") from exc
        return lifecycle

    @staticmethod
    def start_curation_lifecycle(record: StoredConsolidationRun) -> ConsolidationRunLifecycle:
        """Append the only legal pre-Curator receipt after verified fan-in."""
        lifecycle = record.run.lifecycle
        if lifecycle is None:
            raise BrainValidationError("consolidation curation requires a Worker lifecycle")
        try:
            return lifecycle.start_curation()
        except ValueError as exc:
            raise BrainValidationError("consolidation curation lifecycle is invalid") from exc

    @staticmethod
    def close_no_change_lifecycle(
        record: StoredConsolidationRun,
        reason: Literal["snapshot_unavailable", "worker_no_change", "gate_off"],
    ) -> ConsolidationRunLifecycle:
        """Close every Worker slot without manufacturing a fan-in or fault receipt."""
        lifecycle = record.run.lifecycle
        if lifecycle is None:
            raise BrainValidationError("consolidation no-change requires a planned lifecycle")
        try:
            return lifecycle.close_no_change(reason)
        except ValueError as exc:
            raise BrainValidationError("consolidation no-change lifecycle is invalid") from exc

    @staticmethod
    def finish_curation_lifecycle(
        lifecycle: ConsolidationRunLifecycle | None,
        state: Literal["written", "no_change", "review_required", "failed"],
        *,
        udb_case_id: UUID | None = None,
    ) -> ConsolidationRunLifecycle | None:
        """Append one redacted Curator terminal outcome without touching Worker receipts."""
        if lifecycle is None:
            raise BrainValidationError("consolidation curation requires a Worker lifecycle")
        try:
            return lifecycle.finish_curation(state, udb_case_id=udb_case_id)
        except ValueError as exc:
            raise BrainValidationError(
                "consolidation curation terminal lifecycle is invalid"
            ) from exc

    async def persist(
        self,
        record: StoredConsolidationRun,
        *,
        status: str,
        reason: str | None,
        awaiting_resume: bool,
        worker_workflow_id: str | None = None,
        worker_run_id: str | None = None,
        engram: ConsolidationEngramRef | None = None,
        projection: ConsolidationProjectionResult | None = None,
        udb_case_id: UUID | None = None,
        lifecycle: ConsolidationRunLifecycle | None = None,
        dispatch_claim_id: UUID | None = None,
        release_dispatch_claim: bool = True,
    ) -> ConsolidationRun:
        """Validate then persist one state transition, optionally consuming its dispatch claim."""
        try:
            run = ConsolidationRun.model_validate(
                {
                    **record.run.model_dump(mode="json"),
                    "status": status,
                    "reason": reason,
                    "awaiting_resume": awaiting_resume,
                    "worker_workflow_id": (
                        None
                        if status in {"gate_off", "no_change"}
                        else record.run.worker_workflow_id
                        if worker_workflow_id is None
                        else worker_workflow_id
                    ),
                    "worker_run_id": (
                        None
                        if status in {"gate_off", "no_change"}
                        else record.run.worker_run_id
                        if worker_run_id is None
                        else worker_run_id
                    ),
                    "engram": record.run.engram if engram is None else engram,
                    "projection": record.run.projection if projection is None else projection,
                    "udb_case_id": record.run.udb_case_id if udb_case_id is None else udb_case_id,
                    "lifecycle": record.run.lifecycle if lifecycle is None else lifecycle,
                }
            )
        except ValueError as exc:
            raise BrainValidationError("consolidation run transition is invalid") from exc
        updated = record.with_run(run)
        if dispatch_claim_id is None:
            await self._storage.update_consolidation_run(updated)
            await self._trace_recorder.record_terminal(record=updated, run=run)
            return run
        if await self._storage.update_claimed_consolidation_run(
            updated, claim_id=dispatch_claim_id, release_claim=release_dispatch_claim
        ):
            await self._trace_recorder.record_terminal(record=updated, run=run)
            return run
        current = await self._storage.get_consolidation_run(
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            run_id=record.run.run_id,
        )
        return record.run if current is None else current.run

    async def _report_fault(self, tenant_id: str, run_id: UUID) -> UUID | None:
        """Return a fail-soft, run-bound UDB reference with no Worker detail."""
        if self._reporter is None:
            return None
        try:
            return await self._reporter.report_consolidation_fault(
                tenant_id=tenant_id, run_id=run_id
            )
        except Exception:
            return None

    @staticmethod
    def _fail_active_activities(
        lifecycle: ConsolidationRunLifecycle | None,
        failure: ConsolidationActivityFailure | None,
        udb_case_id: UUID | None,
    ) -> ConsolidationRunLifecycle | None:
        """Attach the run UDB case to each started slot using only a closed failure code."""
        if lifecycle is None:
            return lifecycle
        try:
            if lifecycle.curation is not None and lifecycle.curation.states == ("started",):
                return lifecycle.finish_curation("failed", udb_case_id=udb_case_id)
            if failure is None:
                return lifecycle
            for activity in lifecycle.activities:
                if activity.state == "started":
                    lifecycle = lifecycle.fail_activity(
                        activity.slot_id, failure, udb_case_id=udb_case_id
                    )
        except ValueError as exc:
            raise BrainValidationError("consolidation failure lifecycle is invalid") from exc
        return lifecycle


__all__ = ("ConsolidationRunTransitions",)
