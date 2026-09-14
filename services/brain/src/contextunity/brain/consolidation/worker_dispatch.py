"""Brain's narrow port for dispatching a consolidation job to ContextWorker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from contextunity.core.consolidation import (
    ConsolidationJob,
    ConsolidationWorkerResult,
    consolidation_worker_result_has_expected_status_reason,
)
from contextunity.core.consolidation_worker_auth import CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients import WorkerClient
from contextunity.core.sdk.payload import get_bool, get_optional_str, get_str
from contextunity.core.tokens import ContextToken, ProjectBound, mint_service_token
from contextunity.core.types import ContextUnitPayload, is_json_dict

from contextunity.brain.core.exceptions import BrainValidationError

_WORKFLOW_TYPE = "ConsolidationWorkflow"
_READ_TOKEN_ID = "brain-worker-consolidation-read"
_TERMINAL_FAILURE_STATUSES = frozenset({"failed", "canceled", "terminated"})


@dataclass(frozen=True)
class WorkerDispatchReceipt:
    """Reference-only acceptance or immediate terminal outcome from Worker."""

    workflow_id: str
    worker_run_id: str | None
    immediate_result: ConsolidationWorkerResult | None = None


@runtime_checkable
class ConsolidationWorkerPort(Protocol):
    """Worker capability and dispatch contract owned by the Brain coordinator."""

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool: ...

    async def dispatch(
        self,
        *,
        tenant_id: str,
        project_id: str,
        job: ConsolidationJob,
    ) -> WorkerDispatchReceipt: ...

    async def get_task_status(
        self,
        *,
        tenant_id: str,
        project_id: str,
        workflow_id: str,
        job: ConsolidationJob,
    ) -> ConsolidationWorkerResult | None: ...


class WorkerConsolidationDispatcher:
    """Use separate minimal project-bound tokens for Worker read and execute."""

    def __init__(self, *, host: str | None) -> None:
        self._host = host

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        """Read only Worker's exact C0 workflow-capability decision."""
        async with WorkerClient(
            host=self._host, token=self._read_token(tenant_id, project_id)
        ) as client:
            payload = await client.get_workflow_capability(workflow_type=_WORKFLOW_TYPE)
        return get_str(payload, "workflow_type") == _WORKFLOW_TYPE and get_bool(payload, "enabled")

    async def dispatch(
        self,
        *,
        tenant_id: str,
        project_id: str,
        job: ConsolidationJob,
    ) -> WorkerDispatchReceipt:
        """Start one stable Worker identity with no curation-capable authority."""
        _validate_job_owner(job, tenant_id=tenant_id, project_id=project_id)
        async with WorkerClient(
            host=self._host, token=self._execute_token(tenant_id, project_id)
        ) as client:
            payload = await client.start_workflow(
                workflow_type=_WORKFLOW_TYPE,
                args=[job.model_dump(mode="json")],
                workflow_identity=job.run_id,
            )
        return _dispatch_receipt(payload, expected_job=job)

    async def get_task_status(
        self,
        *,
        tenant_id: str,
        project_id: str,
        workflow_id: str,
        job: ConsolidationJob,
    ) -> ConsolidationWorkerResult | None:
        """Read one Worker result with the read-only, project-bound token."""
        _validate_job_owner(job, tenant_id=tenant_id, project_id=project_id)
        async with WorkerClient(
            host=self._host, token=self._read_token(tenant_id, project_id)
        ) as client:
            payload = await client.get_task_status(workflow_id)
        returned_workflow_id = get_optional_str(payload, "workflow_id")
        if returned_workflow_id != workflow_id:
            raise BrainValidationError("Worker consolidation status does not match the workflow")
        status = get_optional_str(payload, "status")
        if not status:
            raise BrainValidationError("Worker consolidation status is invalid")
        if "result" not in payload:
            if status in _TERMINAL_FAILURE_STATUSES:
                return ConsolidationWorkerResult(
                    run_id=job.run_id,
                    plan_digest=job.plan_digest,
                    status="failed",
                    reason="worker_execution_failed",
                )
            return None
        return _worker_result(payload, expected_job=job)

    @staticmethod
    def _read_token(tenant_id: str, project_id: str) -> ContextToken:
        return mint_service_token(
            _READ_TOKEN_ID,
            permissions=(Permissions.WORKER_READ,),
            allowed_tenants=(tenant_id,),
            project_binding=ProjectBound(project_id),
        )

    @staticmethod
    def _execute_token(tenant_id: str, project_id: str) -> ContextToken:
        return mint_service_token(
            CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID,
            permissions=(Permissions.WORKER_EXECUTE,),
            allowed_tenants=(tenant_id,),
            project_binding=ProjectBound(project_id),
        )


def _dispatch_receipt(
    payload: ContextUnitPayload,
    *,
    expected_job: ConsolidationJob,
) -> WorkerDispatchReceipt:
    """Validate Worker output before it can change the Brain-owned run ledger."""
    workflow_id = get_optional_str(payload, "workflow_id")
    if not workflow_id:
        raise BrainValidationError("Worker consolidation dispatch omitted workflow_id")
    immediate_result = (
        _worker_result(payload, expected_job=expected_job) if "result" in payload else None
    )
    return WorkerDispatchReceipt(
        workflow_id=workflow_id,
        worker_run_id=get_optional_str(payload, "run_id"),
        immediate_result=immediate_result,
    )


def _validate_job_owner(job: ConsolidationJob, *, tenant_id: str, project_id: str) -> None:
    """Reject a job whose immutable owner fence differs from the token scope."""
    if job.tenant_id != tenant_id:
        raise BrainValidationError("consolidation Worker job tenant does not match dispatch tenant")
    if job.project_id != project_id:
        raise BrainValidationError(
            "consolidation Worker job project does not match dispatch project"
        )


def _worker_result(
    payload: ContextUnitPayload,
    *,
    expected_job: ConsolidationJob,
) -> ConsolidationWorkerResult:
    """Decode only a typed Worker result bound to Brain's immutable job fence."""
    raw_result = payload.get("result")
    if not is_json_dict(raw_result):
        raise BrainValidationError("Worker consolidation result is invalid")
    try:
        result = ConsolidationWorkerResult.model_validate(raw_result)
    except ValueError as exc:
        raise BrainValidationError("Worker consolidation result is invalid") from exc
    if not worker_result_matches_job(result, expected_job):
        raise BrainValidationError("Worker consolidation result does not match Brain run")
    wire_status = get_optional_str(payload, "status")
    if wire_status not in {"completed", result.status}:
        raise BrainValidationError("Worker consolidation result status is invalid")
    return result


def worker_result_matches_job(result: ConsolidationWorkerResult, job: ConsolidationJob) -> bool:
    """Return whether an untrusted Worker result keeps its closed contract and job fence."""
    return consolidation_worker_result_has_expected_status_reason(result) and (
        result.run_id,
        result.plan_digest,
    ) == (job.run_id, job.plan_digest)


def worker_draft_matches_job(result: ConsolidationWorkerResult, job: ConsolidationJob) -> bool:
    """Return whether a draft-ready result retains every Brain-owned snapshot fence."""
    draft = result.draft
    snapshot = job.snapshot
    return (
        draft is not None
        and snapshot is not None
        and (
            draft.run_id,
            draft.tenant_id,
            draft.project_id,
            draft.plan_digest,
            draft.snapshot_id,
        )
        == (job.run_id, job.tenant_id, job.project_id, job.plan_digest, snapshot.snapshot_id)
    )


__all__ = (
    "ConsolidationWorkerPort",
    "WorkerConsolidationDispatcher",
    "WorkerDispatchReceipt",
)
