"""Default-off admission for one Brain-owned consolidation run."""

from __future__ import annotations

from uuid import uuid4

import grpc
from contextunity.core.consolidation import (
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunLifecycle,
)
from contextunity.core.exceptions import PlatformServiceError

from contextunity.brain.consolidation.worker_dispatch import ConsolidationWorkerPort
from contextunity.brain.core.config.main import ConsolidationConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.protocols.consolidation import ConsolidationAdmissionStorageProtocol


async def select_consolidation_request(
    *,
    subject: EngramVerifiedSubject,
    storage: ConsolidationAdmissionStorageProtocol,
    request: ConsolidationRequest,
) -> ConsolidationRequest:
    """Select the bounded visible evidence union only when the caller supplied none."""
    if request.evidence_refs:
        return request
    references = await storage.select_consolidation_evidence(
        subject=subject,
        scope=request.scope,
        max_candidates=request.evidence_window.max_candidates,
    )
    return request.model_copy(update={"evidence_refs": references})


async def initial_consolidation_run(
    *,
    tenant_id: str,
    project_id: str,
    settings: ConsolidationConfig,
    worker: ConsolidationWorkerPort,
    request: ConsolidationRequest,
) -> ConsolidationRun:
    """Resolve Brain and Worker gates before durable dispatch can begin."""
    request_digest = request.canonical_digest()
    if not settings.enabled:
        return ConsolidationRun(
            run_id=uuid4(),
            operation_id=request.operation_id,
            request_digest=request_digest,
            status="gate_off",
            scope=request.scope,
            reason="brain_gate_off",
        )
    try:
        worker_enabled = await worker.is_enabled(tenant_id=tenant_id, project_id=project_id)
    except (BrainValidationError, PlatformServiceError, grpc.RpcError, OSError, TimeoutError):
        return ConsolidationRun(
            run_id=uuid4(),
            operation_id=request.operation_id,
            request_digest=request_digest,
            status="failed",
            scope=request.scope,
            reason="worker_capability_unavailable",
        )
    if not worker_enabled:
        return ConsolidationRun(
            run_id=uuid4(),
            operation_id=request.operation_id,
            request_digest=request_digest,
            status="gate_off",
            scope=request.scope,
            reason="worker_gate_off",
        )
    if not request.evidence_refs:
        run_id = uuid4()
        return ConsolidationRun(
            run_id=run_id,
            operation_id=request.operation_id,
            request_digest=request_digest,
            status="no_change",
            scope=request.scope,
            reason="no_evidence",
            lifecycle=ConsolidationRunLifecycle.no_change(
                run_id=run_id,
                tenant_id=tenant_id,
                project_id=project_id,
                plan_digest=request_digest,
            ),
        )
    run_id = uuid4()
    return ConsolidationRun(
        run_id=run_id,
        operation_id=request.operation_id,
        request_digest=request_digest,
        status="dispatch_pending",
        scope=request.scope,
        awaiting_resume=True,
        reason="worker_dispatch_pending",
        lifecycle=ConsolidationRunLifecycle.planned(
            run_id=run_id,
            tenant_id=tenant_id,
            project_id=project_id,
            plan_digest=request_digest,
            snapshot_id=run_id,
        ),
    )


__all__ = ("initial_consolidation_run", "select_consolidation_request")
