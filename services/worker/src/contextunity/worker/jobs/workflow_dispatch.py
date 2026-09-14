"""Shared Phase 3 workflow preparation and PATH L execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from contextunity.core.consolidation import ConsolidationJob, ConsolidationWorkerResult
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from contextunity.worker.core.exceptions import WorkerValidationError

from .consolidation_runtime import consolidation_result_to_wire, run_consolidation_cycle
from .embedding_enrichment_contracts import EmbeddingEnrichmentWorkflowRequest
from .memory_synthesis_contracts import MemorySynthesisRequest

type RegisteredWorkflowType = Literal[
    "MemorySynthesisWorkflow",
    "EmbeddingEnrichmentSweepWorkflow",
    "ConsolidationWorkflow",
]
type RegisteredWorkflowRequest = MemorySynthesisRequest | EmbeddingEnrichmentWorkflowRequest | ConsolidationJob

_MEMORY_SYNTHESIS = "MemorySynthesisWorkflow"
_EMBEDDING_ENRICHMENT = "EmbeddingEnrichmentSweepWorkflow"
_CONSOLIDATION = "ConsolidationWorkflow"
_REGISTERED_WORKFLOWS: frozenset[str] = frozenset({_MEMORY_SYNTHESIS, _EMBEDDING_ENRICHMENT, _CONSOLIDATION})


@dataclass(frozen=True, slots=True)
class RegisteredWorkflowInvocation:
    """Operator-resolved invocation shared by Huey and Temporal adapters."""

    workflow_type: RegisteredWorkflowType
    task_queue: str
    request: RegisteredWorkflowRequest


def _single_payload(workflow_args: list[object], *, workflow_type: str) -> JsonDict:
    """Return and validate the optional single JSON workflow payload."""
    if not workflow_args:
        return {}
    if len(workflow_args) != 1:
        raise WorkerValidationError(
            f"{workflow_type} expects 0 or 1 payload argument, got {len(workflow_args)}",
        )
    raw = workflow_args[0]
    if not is_json_dict(raw):
        raise WorkerValidationError(f"{workflow_type} payload must be a JSON object")
    return raw


def _bind_authorized_tenant(
    payload: JsonDict,
    *,
    tenant_id: str,
    workflow_type: str,
) -> JsonDict:
    """Bind workflow input to the already-authorized StartWorkflow tenant."""
    requested = payload.get("tenant_id")
    if requested is not None and requested != tenant_id:
        raise WorkerValidationError(
            f"{workflow_type} tenant_id must match the authorized tenant",
        )
    return {**payload, "tenant_id": tenant_id}


def prepare_registered_workflow(
    workflow_type: str,
    workflow_args: list[object],
    *,
    tenant_id: str,
    authorized_project_id: str | None = None,
) -> RegisteredWorkflowInvocation:
    """Resolve one Phase 3 workflow request identically for Huey and Temporal."""
    if not tenant_id:
        raise WorkerValidationError("tenant_id is required for workflow dispatch")
    payload = _single_payload(workflow_args, workflow_type=workflow_type)

    if workflow_type == _MEMORY_SYNTHESIS:
        request = MemorySynthesisRequest.model_validate(
            _bind_authorized_tenant(
                payload,
                tenant_id=tenant_id,
                workflow_type=workflow_type,
            )
        )
        return RegisteredWorkflowInvocation(
            workflow_type=_MEMORY_SYNTHESIS,
            task_queue="memory-synthesis",
            request=request,
        )

    if workflow_type == _EMBEDDING_ENRICHMENT:
        if any(key != "tenant_id" for key in payload):
            raise WorkerValidationError(
                "EmbeddingEnrichmentSweepWorkflow accepts no caller-controlled settings",
            )
        _bind_authorized_tenant(
            payload,
            tenant_id=tenant_id,
            workflow_type=workflow_type,
        )
        from .embedding_enrichment_runtime import workflow_request_for_tenant

        return RegisteredWorkflowInvocation(
            workflow_type=_EMBEDDING_ENRICHMENT,
            task_queue="embedding-enrichment",
            request=workflow_request_for_tenant(tenant_id),
        )

    if workflow_type == _CONSOLIDATION:
        request = ConsolidationJob.model_validate(payload)
        if request.tenant_id != tenant_id:
            raise WorkerValidationError(
                "ConsolidationWorkflow tenant_id must match the authorized tenant",
            )
        if authorized_project_id is not None and request.project_id != authorized_project_id:
            raise WorkerValidationError(
                "ConsolidationWorkflow project_id must match the authorized project",
            )
        if not consolidation_workflow_enabled(tenant_id):
            raise WorkerValidationError("ConsolidationWorkflow is disabled by Worker policy")
        return RegisteredWorkflowInvocation(
            workflow_type=_CONSOLIDATION,
            task_queue="consolidation",
            request=request,
        )

    known = ", ".join(sorted(_REGISTERED_WORKFLOWS))
    raise WorkerValidationError(
        f"Unknown workflow type {workflow_type!r} on PATH L. Registered: {known}",
    )


async def run_prepared_workflow(
    invocation: RegisteredWorkflowInvocation,
) -> ContextUnitPayload:
    """Execute a prepared invocation through the engine-neutral runtime."""
    request = invocation.request
    if isinstance(request, MemorySynthesisRequest):
        from .memory_synthesis_runtime import run_memory_synthesis, run_to_wire

        return run_to_wire(await run_memory_synthesis(request))

    if isinstance(request, ConsolidationJob):
        return consolidation_result_to_wire(await _run_consolidation_with_retry(request))

    from .embedding_enrichment_runtime import run_embedding_enrichment

    return (await run_embedding_enrichment(request)).model_dump()


async def _run_consolidation_with_retry(job: ConsolidationJob) -> ConsolidationWorkerResult:
    """Retry only the idempotent PATH L activity body under the C0 attempt bound."""
    from contextunity.worker.config import get_config

    max_attempts = get_config().consolidation_cycle.max_activity_attempts
    for attempt in range(max_attempts):
        try:
            return await run_consolidation_cycle(job)
        except Exception:
            if attempt + 1 == max_attempts:
                raise
    raise AssertionError("consolidation retry loop exhausted without an outcome")


def registered_workflow_types() -> frozenset[str]:
    """Return Phase 3 workflow types supported by both execution engines."""
    return _REGISTERED_WORKFLOWS


def consolidation_workflow_enabled(tenant_id: str) -> bool:
    """Return the Worker C0 admission decision for one exact tenant."""
    from contextunity.worker.config import get_config

    config = get_config()
    return config.consolidation_cycle.enabled and tenant_id in config.tenant_ids


def workflow_capability(workflow_type: str, *, tenant_id: str) -> bool:
    """Resolve the narrowly exposed C0 admission decision without dispatching."""
    if workflow_type != _CONSOLIDATION:
        raise WorkerValidationError(f"Workflow capability is unavailable for {workflow_type!r}")
    return consolidation_workflow_enabled(tenant_id)


async def run_registered_workflow(
    workflow_type: str,
    workflow_args: list[object],
    *,
    tenant_id: str,
) -> ContextUnitPayload:
    """Prepare and execute one registered workflow through shared business logic."""
    invocation = prepare_registered_workflow(
        workflow_type,
        workflow_args,
        tenant_id=tenant_id,
    )
    return await run_prepared_workflow(invocation)


__all__ = [
    "RegisteredWorkflowInvocation",
    "consolidation_workflow_enabled",
    "prepare_registered_workflow",
    "registered_workflow_types",
    "run_prepared_workflow",
    "run_registered_workflow",
    "workflow_capability",
]
