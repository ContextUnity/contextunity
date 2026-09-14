"""Brain owns consolidation admission, completion, and its sole Curator write."""

from __future__ import annotations

from uuid import UUID

import grpc
from contextunity.core.consolidation import (
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationWorkerResult,
)
from contextunity.core.exceptions import PlatformServiceError

from contextunity.brain.core.config.main import ConsolidationConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.curator import EngramCurator
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.udb_reporter import BrainUdbReporter

from . import worker_dispatch
from .admission import initial_consolidation_run, select_consolidation_request
from .claim_lease import ConsolidationClaimLeaseLost
from .curation import ConsolidationCurationExecutor
from .explanation import ConsolidationRunExplanationMixin
from .models import StoredConsolidationRun
from .trace import ConsolidationTraceRecorder
from .transitions import ConsolidationRunTransitions
from .worker_dispatch import ConsolidationWorkerPort, WorkerDispatchReceipt


class ConsolidationCoordinator(ConsolidationRunExplanationMixin):
    def __init__(
        self,
        *,
        storage: BrainStorageProtocol,
        settings: ConsolidationConfig,
        worker: ConsolidationWorkerPort,
        curator: EngramCurator,
        reporter: BrainUdbReporter | None = None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._worker = worker
        self._curator = curator
        self._transitions = ConsolidationRunTransitions(
            storage=storage,
            reporter=reporter,
            trace_recorder=ConsolidationTraceRecorder(storage=storage),
        )
        self._curation = ConsolidationCurationExecutor(
            curator=curator, transitions=self._transitions
        )

    async def start(
        self,
        *,
        subject: EngramVerifiedSubject,
        request: ConsolidationRequest,
    ) -> ConsolidationRun:
        tenant_id, user_id, project_id = subject.row_keys()
        request = await select_consolidation_request(
            subject=subject, storage=self._storage, request=request
        )
        initial = await initial_consolidation_run(
            tenant_id=tenant_id,
            project_id=project_id,
            settings=self._settings,
            worker=self._worker,
            request=request,
        )
        record = StoredConsolidationRun(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=request,
            run=initial,
        )
        stored = await self._storage.create_or_get_consolidation_run(record)
        await self._transitions.record_initial_terminal(stored)
        if initial.status == "failed" and stored.run.run_id == initial.run_id:
            return await self._transitions.actionable_failure(
                stored,
                reason=stored.run.reason or "worker_capability_unavailable",
            )
        if stored.run.status == "running":
            return await self._reconcile_running(subject, stored)
        if initial.status != "dispatch_pending" or stored.run.status != "dispatch_pending":
            return stored.run
        dispatch_claim_id = await self._storage.claim_consolidation_dispatch(stored)
        if dispatch_claim_id is None:
            return stored.run
        return await self._dispatch(subject, stored, dispatch_claim_id=dispatch_claim_id)

    async def _dispatch(
        self,
        subject: EngramVerifiedSubject,
        record: StoredConsolidationRun,
        *,
        dispatch_claim_id: UUID,
    ) -> ConsolidationRun:
        snapshot = await self._storage.get_consolidation_evidence_snapshot(
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            run_id=record.run.run_id,
        )
        if snapshot is None:
            try:
                materialized = await self._storage.materialize_consolidation_evidence_snapshot(
                    subject=subject,
                    run=record,
                    snapshot_id=record.run.run_id,
                )
            except BrainValidationError:
                return await self._transitions.persist_expected_no_change(
                    record,
                    status="no_change",
                    reason="evidence_unavailable",
                    activity_reason="snapshot_unavailable",
                    dispatch_claim_id=dispatch_claim_id,
                )
            snapshot = await self._storage.create_or_get_consolidation_evidence_snapshot(
                run=record,
                snapshot=materialized,
            )
        if (
            started := await self._transitions.persist_dispatch_started(
                record, dispatch_claim_id=dispatch_claim_id
            )
        ) is None:
            return await self._transitions.actionable_failure(
                record,
                reason="worker_result_invalid",
                activity_failure="result_invalid",
                dispatch_claim_id=dispatch_claim_id,
            )
        record = started
        job = ConsolidationJob(
            run_id=record.run.run_id,
            tenant_id=record.tenant_id,
            project_id=record.project_id,
            request=record.request,
            plan_digest=record.run.request_digest,
            snapshot=snapshot,
        )
        try:
            receipt = await self._transitions.execute_with_live_claim(
                record,
                claim_id=dispatch_claim_id,
                operation=lambda: self._worker.dispatch(
                    tenant_id=record.tenant_id,
                    project_id=record.project_id,
                    job=job,
                ),
            )
        except ConsolidationClaimLeaseLost:
            return await self._current_run(record)
        except (BrainValidationError, PlatformServiceError, grpc.RpcError, OSError, TimeoutError):
            return await self._transitions.persist(
                record,
                status="dispatch_pending",
                reason="worker_dispatch_unconfirmed",
                awaiting_resume=True,
                dispatch_claim_id=dispatch_claim_id,
            )
        return await self._persist_dispatch_receipt(
            subject, record, job, receipt, dispatch_claim_id=dispatch_claim_id
        )

    async def _persist_dispatch_receipt(
        self,
        subject: EngramVerifiedSubject,
        record: StoredConsolidationRun,
        job: ConsolidationJob,
        receipt: WorkerDispatchReceipt,
        *,
        dispatch_claim_id: UUID,
    ) -> ConsolidationRun:
        immediate = receipt.immediate_result
        if immediate is None:
            return await self._transitions.persist(
                record,
                status="running",
                reason=None,
                awaiting_resume=False,
                worker_workflow_id=receipt.workflow_id,
                worker_run_id=receipt.worker_run_id,
                dispatch_claim_id=dispatch_claim_id,
            )
        return await self._complete_worker_result(
            subject,
            record,
            job,
            immediate,
            receipt.workflow_id,
            receipt.worker_run_id,
            dispatch_claim_id=dispatch_claim_id,
        )

    async def _reconcile_running(
        self, subject: EngramVerifiedSubject, record: StoredConsolidationRun
    ) -> ConsolidationRun:
        reconciliation_claim_id = await self._storage.claim_consolidation_reconciliation(record)
        if reconciliation_claim_id is None:
            return await self._current_run(record)
        workflow_id = record.run.worker_workflow_id
        if workflow_id is None:
            return await self._transitions.actionable_failure(
                record,
                reason="worker_receipt_missing",
                activity_failure="receipt_missing",
                dispatch_claim_id=reconciliation_claim_id,
            )
        snapshot = await self._storage.get_consolidation_evidence_snapshot(
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            run_id=record.run.run_id,
        )
        if snapshot is None:
            return await self._transitions.actionable_failure(
                record,
                reason="evidence_snapshot_missing",
                activity_failure="receipt_missing",
                dispatch_claim_id=reconciliation_claim_id,
            )
        job = ConsolidationJob(
            run_id=record.run.run_id,
            tenant_id=record.tenant_id,
            project_id=record.project_id,
            request=record.request,
            plan_digest=record.run.request_digest,
            snapshot=snapshot,
        )
        try:
            result = await self._transitions.execute_with_live_claim(
                record,
                claim_id=reconciliation_claim_id,
                operation=lambda: self._worker.get_task_status(
                    tenant_id=record.tenant_id,
                    project_id=record.project_id,
                    workflow_id=workflow_id,
                    job=job,
                ),
            )
        except ConsolidationClaimLeaseLost:
            return await self._current_run(record)
        except BrainValidationError:
            return await self._transitions.actionable_failure(
                record,
                reason="worker_status_invalid",
                activity_failure="status_invalid",
                dispatch_claim_id=reconciliation_claim_id,
            )
        except (PlatformServiceError, grpc.RpcError, OSError, TimeoutError):
            return await self._release_reconciliation_claim(record, reconciliation_claim_id)
        if result is None:
            return await self._release_reconciliation_claim(record, reconciliation_claim_id)
        return await self._complete_worker_result(
            subject,
            record,
            job,
            result,
            workflow_id,
            record.run.worker_run_id,
            dispatch_claim_id=reconciliation_claim_id,
        )

    async def _release_reconciliation_claim(
        self, record: StoredConsolidationRun, claim_id: UUID
    ) -> ConsolidationRun:
        """Release an idle reconciliation lease without regressing the durable run."""
        if await self._storage.update_claimed_consolidation_run(record, claim_id=claim_id):
            return record.run
        return await self._current_run(record)

    async def _current_run(self, record: StoredConsolidationRun) -> ConsolidationRun:
        """Return the current durable ledger state after a claim race."""
        return await self._transitions.current_run(record)

    async def _complete_worker_result(
        self,
        subject: EngramVerifiedSubject,
        record: StoredConsolidationRun,
        job: ConsolidationJob,
        result: ConsolidationWorkerResult,
        workflow_id: str,
        worker_run_id: str | None,
        *,
        dispatch_claim_id: UUID | None = None,
    ) -> ConsolidationRun:
        if not worker_dispatch.worker_result_matches_job(result, job):
            return await self._transitions.actionable_failure(
                record,
                reason="worker_result_invalid",
                worker_workflow_id=workflow_id,
                worker_run_id=worker_run_id,
                activity_failure="result_invalid",
                dispatch_claim_id=dispatch_claim_id,
            )
        if result.status == "gate_off":
            return await self._transitions.persist_expected_no_change(
                record,
                status="gate_off",
                reason=result.reason,
                activity_reason="gate_off",
                dispatch_claim_id=dispatch_claim_id,
            )
        if result.status == "no_change":
            return await self._transitions.persist_expected_no_change(
                record,
                status="no_change",
                reason=result.reason,
                activity_reason="worker_no_change",
                dispatch_claim_id=dispatch_claim_id,
            )
        if result.status == "failed":
            return await self._transitions.actionable_failure(
                record,
                reason=result.reason,
                worker_workflow_id=workflow_id,
                worker_run_id=worker_run_id,
                activity_failure="execution_failed",
                dispatch_claim_id=dispatch_claim_id,
            )
        draft = result.draft
        if (
            draft is None
            or job.snapshot is None
            or not worker_dispatch.worker_draft_matches_job(result, job)
        ):
            return await self._transitions.actionable_failure(
                record,
                reason="worker_draft_invalid",
                activity_failure="result_invalid",
                dispatch_claim_id=dispatch_claim_id,
            )
        if (
            completed := await self._transitions.persist_verified_fan_in(
                record,
                result,
                worker_workflow_id=workflow_id,
                worker_run_id=worker_run_id,
                dispatch_claim_id=dispatch_claim_id,
            )
        ) is None:
            return await self._transitions.actionable_failure(
                record,
                reason="worker_draft_invalid",
                activity_failure="result_invalid",
                dispatch_claim_id=dispatch_claim_id,
            )
        record = completed
        return await self._curation.curate(
            subject=subject,
            record=record,
            job=job,
            draft=draft,
            worker_workflow_id=workflow_id,
            worker_run_id=worker_run_id,
            dispatch_claim_id=dispatch_claim_id,
        )


__all__ = ("ConsolidationCoordinator",)
