"""Documentation job producers, planning, and durable runner registration."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Callable

from contextunity.core.types import JsonDict

from contextunity.forge.documentation import execution as _execution
from contextunity.forge.documentation import lifecycle as _lifecycle
from contextunity.forge.documentation import service as _service
from contextunity.forge.documentation.execution import (
    DocumentOperation as _Operation,
)
from contextunity.forge.documentation.execution import (
    delete_source as _delete_source,
)
from contextunity.forge.documentation.execution import (
    upsert as _execute_upsert,
)
from contextunity.forge.documentation.planning import (
    json_strings as _json_strings,
)
from contextunity.forge.documentation.planning import (
    normalize_deleted as _normalize_deleted,
)
from contextunity.forge.documentation.planning import (
    normalize_paths as _normalize_paths,
)
from contextunity.forge.documentation.planning import (
    operations as _operations,
)
from contextunity.forge.documentation.refresh import ingest_discovered_document
from contextunity.forge.documentation.sources import SERVICES
from contextunity.forge.jobs.contracts import (
    DOCS_DELETE_KIND,
    DOCS_REFRESH_KIND,
    DOCS_RENAME_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.errors import (
    ForgeJobConflictError,
    ForgeJobHandlerError,
    ForgeJobNotFoundError,
)
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository
from contextunity.forge.jobs.runtime import open_job_repository, resolve_job_workspace
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract
from contextunity.forge.workspace.identity import LocalWorkspace

from .contracts import DocJobResult, DocJobStatus

_DOC_KINDS = frozenset({DOCS_REFRESH_KIND, DOCS_DELETE_KIND, DOCS_RENAME_KIND})
ingestion = _service
_require_source_produces_admissible_records = _execution.require_source_produces_admissible_records
_source_revision = _execution.source_revision
_trusted_source_path = _execution.trusted_source_path
document_lifecycle_operation_id = _lifecycle.document_lifecycle_operation_id
_receipt_completes_operation = _lifecycle.receipt_completes_operation


def _request_identity(kind: str, payload: JsonDict) -> tuple[str, str]:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{kind}\0{encoded}".encode()).hexdigest()
    return f"docs:{digest}", digest


def _enqueue(
    kind: str, payload: JsonDict, *, workspace: LocalWorkspace | None = None
) -> DocJobResult:
    resolved_workspace = workspace or resolve_job_workspace()
    resource_key, request_digest = _request_identity(kind, payload)
    result = open_job_repository(resolved_workspace).enqueue(
        workspace_id=resolved_workspace.workspace_id,
        kind=kind,
        resource_key=resource_key,
        revision=request_digest,
        payload=payload,
    )
    return {
        "job_id": result["job_id"],
        "status": result["state"],
        "sequence": result["sequence"],
        "revision": result["revision"],
    }


def enqueue_doc_refresh_job(
    *,
    service: str | None = None,
    force: bool = False,
    paths: list[str] | None = None,
    deleted_source_paths: list[str] | None = None,
    workspace: LocalWorkspace | None = None,
) -> DocJobResult:
    normalized_paths = _normalize_paths(paths)
    normalized_deleted = _normalize_deleted(deleted_source_paths)
    normalized_service = service.strip() if service is not None else None
    if normalized_service is not None and normalized_service not in SERVICES:
        raise ForgeLabInvalidArgumentError("Unknown documentation service filter")
    if normalized_service is not None and normalized_paths:
        raise ForgeLabInvalidArgumentError(
            "Documentation service filter cannot be combined with explicit paths"
        )
    payload: JsonDict = {
        "service": normalized_service,
        "force": force,
        "paths": _json_strings(normalized_paths) if normalized_paths is not None else None,
        "deleted_source_paths": _json_strings(normalized_deleted),
    }
    return _enqueue(DOCS_REFRESH_KIND, payload, workspace=workspace)


def enqueue_doc_delete_job(source_paths: list[str]) -> DocJobResult:
    normalized = _normalize_deleted(source_paths)
    if not normalized:
        raise ForgeLabInvalidArgumentError("Documentation deletion requires at least one source")
    return _enqueue(DOCS_DELETE_KIND, {"source_paths": _json_strings(normalized)})


def enqueue_doc_rename_job(from_source_path: str, replacement_path: str) -> DocJobResult:
    deleted = _normalize_deleted([from_source_path])
    replacement = _normalize_paths([replacement_path])
    assert replacement is not None
    return _enqueue(
        DOCS_RENAME_KIND,
        {"from_source_path": deleted[0], "replacement_path": replacement[0]},
    )


def _validate_job_id(job_id: str) -> str:
    if len(job_id) != 36:
        raise ForgeLabInvalidArgumentError("Invalid documentation job ID")
    try:
        parsed = uuid.UUID(job_id)
    except ValueError as error:
        raise ForgeLabInvalidArgumentError("Invalid documentation job ID") from error
    if str(parsed) != job_id:
        raise ForgeLabInvalidArgumentError("Invalid documentation job ID")
    return job_id


def get_doc_job_status(job_id: str) -> DocJobStatus:
    job_id = _validate_job_id(job_id)
    workspace = resolve_job_workspace()
    try:
        status = open_job_repository(workspace).status(
            workspace_id=workspace.workspace_id, job_id=job_id
        )
    except ForgeJobNotFoundError:
        return {
            "job_id": job_id,
            "status": "not_found",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": "job_not_found",
            "successor_job_id": None,
            "successor_state": None,
        }
    if status["kind"] not in _DOC_KINDS:
        return {
            "job_id": job_id,
            "status": "not_found",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": "job_not_found",
            "successor_job_id": None,
            "successor_state": None,
        }
    return {
        "job_id": job_id,
        "status": status["state"],
        "files_total": status["items_total"],
        "files_completed": status["items_completed"],
        "files_failed": status["items_failed"],
        "error": status["error_code"],
        "successor_job_id": status.get("successor_job_id"),
        "successor_state": status.get("successor_state"),
    }


async def _upsert(
    operation: _Operation,
    workspace: LocalWorkspace,
    *,
    claim: ClaimedJob,
    repository: ForgeJobRepository,
    effect_authority: Callable[[], None] | None = None,
) -> None:
    """Compose the execution owner with the production ingest boundary."""
    await _execute_upsert(
        operation,
        workspace,
        claim=claim,
        repository=repository,
        ingest_document=ingest_discovered_document,
        effect_authority=effect_authority,
    )


def register_documentation_jobs(
    registry: ForgeJobRegistry,
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
    *,
    effect_authority: Callable[[], None] | None = None,
) -> None:
    async def handle(claim: ClaimedJob) -> None:
        require_local_mcp_write_contract()
        operations = await asyncio.to_thread(_operations, claim, workspace)
        plan_digest = hashlib.sha256(
            json.dumps(operations, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        try:
            if effect_authority is not None:
                effect_authority()
            repository.bind_plan(claim, plan_digest=plan_digest, items_total=len(operations))
        except ForgeJobConflictError as error:
            raise ForgeJobHandlerError("operation_set_changed", retryable=False) from error
        completed = claim["items_completed"]
        failed = claim["items_failed"]
        position = completed + failed
        replayed_same_plan = False
        while position < len(operations):
            operation = operations[position]
            try:
                repository.assert_claim_active(claim)
                if operation["operation"] == "delete":
                    await _delete_source(
                        operation["source_path"],
                        workspace,
                        claim=claim,
                        repository=repository,
                        effect_authority=effect_authority,
                    )
                else:
                    await _upsert(
                        operation,
                        workspace,
                        claim=claim,
                        repository=repository,
                        effect_authority=effect_authority,
                    )
                completed += 1
                position += 1
            except ForgeJobHandlerError as error:
                if error.error_code == "source_revision_changed":
                    latest_operations = await asyncio.to_thread(_operations, claim, workspace)
                    latest_plan_digest = hashlib.sha256(
                        json.dumps(
                            latest_operations, sort_keys=True, separators=(",", ":")
                        ).encode()
                    ).hexdigest()
                    if effect_authority is not None:
                        effect_authority()
                    replacement = repository.replace_with_successor(
                        claim,
                        revision=latest_plan_digest,
                        payload=claim["payload"],
                        policy=EnqueuePolicy.for_recovery_continuation(),
                        candidate_plan_digest=latest_plan_digest,
                    )
                    if replacement.get("outcome") == "same_plan":
                        if replayed_same_plan:
                            raise ForgeJobHandlerError(
                                "source_revision_changed", retryable=True
                            ) from error
                        replayed_same_plan = True
                        operations = latest_operations
                        continue
                    return
                if error.retryable or error.error_code == "brain_stale_source_revision":
                    raise
                failed += 1
                position += 1
                if effect_authority is not None:
                    effect_authority()
                repository.update_progress(
                    claim,
                    items_total=len(operations),
                    items_completed=completed,
                    items_failed=failed,
                )
                if operation["operation"] == "delete":
                    raise
                continue
            if effect_authority is not None:
                effect_authority()
            repository.update_progress(
                claim,
                items_total=len(operations),
                items_completed=completed,
                items_failed=failed,
            )
        if failed:
            raise ForgeJobHandlerError("documentation_item_failed", retryable=False)
        if effect_authority is not None:
            effect_authority()
        repository.update_progress(
            claim,
            items_total=len(operations),
            items_completed=len(operations),
            items_failed=0,
        )
        if effect_authority is not None:
            effect_authority()
        repository.complete(claim, result_code="documentation_updated")

    registry.register(DOCS_REFRESH_KIND, handle)
    registry.register(DOCS_DELETE_KIND, handle)
    registry.register(DOCS_RENAME_KIND, handle)


__all__ = [
    "enqueue_doc_delete_job",
    "enqueue_doc_refresh_job",
    "enqueue_doc_rename_job",
    "get_doc_job_status",
    "register_documentation_jobs",
]
