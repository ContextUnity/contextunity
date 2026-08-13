"""Typed documentation producers and durable Forge job handler."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import unicodedata
import uuid
from pathlib import Path, PurePosixPath
from typing import Literal, TypedDict

from contextunity.core.cell_source import (
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentSourceRef,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import JsonDict, JsonValue, is_object_list

from contextunity.forge.documentation import service as ingestion
from contextunity.forge.documentation.contracts import (
    MAX_PATH_LENGTH,
    MAX_PATHS_PER_JOB,
    DocJobResult,
    DocJobStatus,
)
from contextunity.forge.documentation.normalization import normalize_document_records
from contextunity.forge.documentation.refresh import (
    document_workspace_scope,
    ingest_discovered_document,
)
from contextunity.forge.documentation.sources import (
    DOCUMENT_SOURCE_EXTENSIONS,
    SERVICES,
    read_document_source_bytes,
    validate_document_source_path,
)
from contextunity.forge.jobs.contracts import (
    DOCS_DELETE_KIND,
    DOCS_REFRESH_KIND,
    DOCS_RENAME_KIND,
    ClaimedJob,
    DocumentLifecycleOperation,
    DocumentLifecycleOutcome,
    DocumentLifecycleReceipt,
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

_MAX_DELETE_TARGETS = 1_000
_DOC_KINDS = frozenset({DOCS_REFRESH_KIND, DOCS_DELETE_KIND, DOCS_RENAME_KIND})
_DOCUMENT_LIFECYCLE_OPERATION_NAMESPACE = uuid.UUID("d2b3e34e-4ec8-5e92-8919-078e0cb0a593")


class _Operation(TypedDict):
    operation: Literal["upsert", "delete"]
    source_path: str
    path: str
    service: str
    source_group: str
    revision: str
    force: bool


def document_lifecycle_operation_id(
    *,
    workspace_id: str,
    job_id: str,
    document_key: str,
    operation: DocumentLifecycleOperation,
    input_revision: str,
) -> uuid.UUID:
    values = (
        "forge-document-lifecycle-operation/v1",
        workspace_id,
        job_id,
        document_key,
        operation,
        input_revision,
    )
    if any(unicodedata.normalize("NFC", value) != value or "\x00" in value for value in values):
        raise ForgeJobHandlerError("invalid_document_lifecycle_operation", retryable=False)
    return uuid.uuid5(_DOCUMENT_LIFECYCLE_OPERATION_NAMESPACE, "\0".join(values))


def _receipt_completes_operation(
    receipt: DocumentLifecycleReceipt,
    *,
    claim: ClaimedJob,
    document_key: str,
    operation: DocumentLifecycleOperation,
    input_revision: str,
) -> bool:
    """Recognize a durable side effect from this exact job after a worker crash."""
    if (
        receipt["job_id"] != claim["job_id"]
        or receipt["document_key"] != document_key
        or receipt["operation"] != operation
        or receipt["input_revision"] != input_revision
    ):
        return False
    expected_operation_id = document_lifecycle_operation_id(
        workspace_id=claim["workspace_id"],
        job_id=claim["job_id"],
        document_key=document_key,
        operation=operation,
        input_revision=input_revision,
    )
    return receipt["operation_id"] == str(expected_operation_id)


def _normalize_paths(paths: list[str] | None) -> list[str] | None:
    if paths is None:
        return None
    if len(paths) > MAX_PATHS_PER_JOB:
        raise ForgeLabInvalidArgumentError(
            f"Documentation refresh accepts at most {MAX_PATHS_PER_JOB} paths"
        )
    normalized: set[str] = set()
    for raw in paths:
        path = PurePosixPath(raw)
        if (
            not raw
            or len(raw) > MAX_PATH_LENGTH
            or path.is_absolute()
            or ".." in path.parts
            or "\x00" in raw
        ):
            raise ForgeLabInvalidArgumentError("Invalid workspace-relative documentation path")
        try:
            validate_document_source_path(path.as_posix())
        except ValueError as error:
            raise ForgeLabInvalidArgumentError(
                "Invalid workspace-relative documentation path"
            ) from error
        normalized.add(path.as_posix())
    return sorted(normalized)


def _normalize_deleted(source_paths: list[str] | None) -> list[str]:
    if source_paths is None:
        return []
    if len(source_paths) > MAX_PATHS_PER_JOB:
        raise ForgeLabInvalidArgumentError(
            f"Documentation deletion accepts at most {MAX_PATHS_PER_JOB} source paths"
        )
    normalized: set[str] = set()
    for raw in source_paths:
        path = PurePosixPath(raw)
        if (
            not raw
            or len(raw) > MAX_PATH_LENGTH
            or path.is_absolute()
            or ".." in path.parts
            or "\x00" in raw
            or path.suffix.lower() not in DOCUMENT_SOURCE_EXTENSIONS
        ):
            raise ForgeLabInvalidArgumentError("Invalid documentation source path for deletion")
        try:
            validate_document_source_path(path.as_posix())
        except ValueError as error:
            raise ForgeLabInvalidArgumentError(
                "Invalid documentation source path for deletion"
            ) from error
        normalized.add(path.as_posix())
    return sorted(normalized)


def _json_strings(values: list[str]) -> list[JsonValue]:
    return [value for value in values]


def _request_identity(kind: str, payload: JsonDict) -> tuple[str, str]:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{kind}\0{encoded}".encode()).hexdigest()
    return f"docs:{digest}", digest


def _enqueue(
    kind: str, payload: JsonDict, *, workspace: LocalWorkspace | None = None
) -> DocJobResult:
    resolved_workspace = workspace or resolve_job_workspace()
    resource_key, request_digest = _request_identity(kind, payload)
    revision = request_digest
    result = open_job_repository(resolved_workspace).enqueue(
        workspace_id=resolved_workspace.workspace_id,
        kind=kind,
        resource_key=resource_key,
        revision=revision,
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
    payload: JsonDict = {"source_paths": _json_strings(normalized)}
    return _enqueue(DOCS_DELETE_KIND, payload)


def enqueue_doc_rename_job(from_source_path: str, replacement_path: str) -> DocJobResult:
    deleted = _normalize_deleted([from_source_path])
    replacement = _normalize_paths([replacement_path])
    assert replacement is not None
    payload: JsonDict = {
        "from_source_path": deleted[0],
        "replacement_path": replacement[0],
    }
    return _enqueue(DOCS_RENAME_KIND, payload)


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
            workspace_id=workspace.workspace_id,
            job_id=job_id,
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


def _source_revision(workspace: LocalWorkspace, source_path: str, *, max_file_bytes: int) -> str:
    try:
        content = read_document_source_bytes(
            workspace.root,
            source_path,
            max_file_bytes=max_file_bytes,
        )
    except ValueError as error:
        code = "source_too_large" if str(error) == "file_too_large" else "invalid_source"
        raise ForgeJobHandlerError(code, retryable=False) from error
    return hashlib.sha256(content).hexdigest()


def _require_source_produces_admissible_records(
    workspace: LocalWorkspace,
    *,
    source_path: str,
    input_revision: str,
    document_key: str,
    max_file_bytes: int,
) -> None:
    try:
        raw = read_document_source_bytes(
            workspace.root,
            source_path,
            max_file_bytes=max_file_bytes,
        )
        normalize_document_records(
            source_path=source_path,
            raw=raw,
            input_revision=input_revision,
            document_key=document_key,
        )
    except ValueError as error:
        raise ForgeJobHandlerError("invalid_source", retryable=False) from error


def _require_deleted_source_absent(workspace: LocalWorkspace, source_path: str) -> None:
    """Reject a recreated delete target or any symlink in its unresolved path."""
    relative = PurePosixPath(source_path)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ForgeJobHandlerError("source_recreated", retryable=False)
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    try:
        descriptor = os.open(workspace.root, directory_flags)
    except OSError as error:
        raise ForgeJobHandlerError("source_recreated", retryable=False) from error
    try:
        for part in relative.parts[:-1]:
            try:
                child = os.open(part, directory_flags, dir_fd=descriptor)
            except FileNotFoundError:
                return
            except OSError as error:
                raise ForgeJobHandlerError("source_recreated", retryable=False) from error
            os.close(descriptor)
            descriptor = child
        try:
            os.stat(relative.parts[-1], dir_fd=descriptor, follow_symlinks=False)
        except FileNotFoundError:
            return
        except OSError as error:
            raise ForgeJobHandlerError("source_recreated", retryable=False) from error
        raise ForgeJobHandlerError("source_recreated", retryable=False)
    finally:
        os.close(descriptor)


def _strict_payload(claim: ClaimedJob, expected: set[str]) -> JsonDict:
    payload = claim["payload"]
    if set(payload) != expected:
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    return payload


def _string_list(value: object) -> list[str]:
    if not is_object_list(value):
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    result: list[str] = []
    for index in range(len(value)):
        item: object = value[index]
        if not isinstance(item, str):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        result.append(item)
    return result


async def _delete_source(
    source_path: str,
    workspace: LocalWorkspace,
    *,
    claim: ClaimedJob,
    repository: ForgeJobRepository,
) -> None:
    _require_deleted_source_absent(workspace, source_path)
    document_key = f"forge:{workspace.workspace_id}:{source_path}"
    active = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    if active is not None and _receipt_completes_operation(
        active,
        claim=claim,
        document_key=document_key,
        operation="delete",
        input_revision=active["input_revision"],
    ):
        if active["state"] != "deleted" or active["outcome"] != "deleted":
            raise ForgeJobHandlerError("invalid_document_lifecycle_receipt", retryable=False)
        return
    if active is None or active["state"] != "active":
        raise ForgeJobHandlerError("missing_document_lifecycle_receipt", retryable=False)
    operation_id = document_lifecycle_operation_id(
        workspace_id=workspace.workspace_id,
        job_id=claim["job_id"],
        document_key=document_key,
        operation="delete",
        input_revision=active["input_revision"],
    )
    repository.assert_claim_active(claim)
    _require_deleted_source_absent(workspace, source_path)
    try:
        async with ingestion.open_brain_for_refresh() as brain:
            result = await brain.delete_document(
                command=DeleteCellSourceCommand(
                    operation_id=operation_id,
                    subject=CellSourceSubject(tenant_id=ingestion.documentation_tenant()),
                    source=DocumentSourceRef(source_path=source_path),
                    scope_path=document_workspace_scope(workspace.workspace_id),
                    expected_revision_id=uuid.UUID(active["revision_id"]),
                )
            )
    except ConfigurationError as error:
        raise ForgeJobHandlerError("brain_service_credential_invalid", retryable=False) from error
    if (
        result.outcome != "deleted"
        or result.state != "deleted"
        or str(result.source_id) != active["source_id"]
        or result.previous_revision_id != uuid.UUID(active["revision_id"])
    ):
        raise ForgeJobHandlerError("invalid_document_lifecycle_delete_result", retryable=False)
    repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": str(operation_id),
            "document_key": document_key,
            "input_revision": active["input_revision"],
            "expected_revision_id": active["revision_id"],
            "source_id": str(result.source_id),
            "revision_id": str(result.revision_id),
            "previous_revision_id": str(result.previous_revision_id)
            if result.previous_revision_id
            else None,
            "operation": "delete",
            "outcome": result.outcome,
            "state": result.state,
        },
    )


def _trusted_source_path(workspace: LocalWorkspace, raw: str) -> Path:
    unresolved = Path(raw)
    if not unresolved.is_absolute():
        unresolved = workspace.root / unresolved
    try:
        relative = unresolved.relative_to(workspace.root)
    except ValueError as error:
        raise ForgeJobHandlerError("source_outside_workspace", retryable=False) from error
    current = workspace.root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise ForgeJobHandlerError("invalid_source", retryable=False)
    resolved = current.resolve()
    try:
        resolved.relative_to(workspace.root)
    except ValueError as error:
        raise ForgeJobHandlerError("source_outside_workspace", retryable=False) from error
    if not resolved.is_file():
        raise ForgeJobHandlerError("invalid_source", retryable=False)
    return resolved


async def _upsert(
    operation: _Operation,
    workspace: LocalWorkspace,
    *,
    claim: ClaimedJob,
    repository: ForgeJobRepository,
) -> None:
    config = ingestion.get_config()
    path = _trusted_source_path(workspace, operation["path"])
    expected_path = workspace.root.joinpath(*PurePosixPath(operation["source_path"]).parts)
    if path != expected_path:
        raise ForgeJobHandlerError("invalid_source", retryable=False)
    if (
        _source_revision(
            workspace,
            operation["source_path"],
            max_file_bytes=config.librarian_max_file_bytes,
        )
        != operation["revision"]
    ):
        raise ForgeJobHandlerError("source_revision_changed", retryable=False)
    document_key = f"forge:{workspace.workspace_id}:{operation['source_path']}"
    previous = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    if (
        previous is not None
        and previous["state"] == "active"
        and previous["outcome"] in {"created", "replaced", "reactivated"}
        and previous["operation"] in {"create", "replace", "reactivate"}
        and _receipt_completes_operation(
            previous,
            claim=claim,
            document_key=document_key,
            operation=previous["operation"],
            input_revision=operation["revision"],
        )
    ):
        return
    if previous is None:
        lifecycle_operation: DocumentLifecycleOperation = "create"
        expected_revision_id = None
        reactivate_deleted = False
    elif previous["state"] == "active":
        if previous["input_revision"] == operation["revision"] and not operation["force"]:
            return
        lifecycle_operation = "replace"
        expected_revision_id = uuid.UUID(previous["revision_id"])
        reactivate_deleted = False
    else:
        lifecycle_operation = "reactivate"
        expected_revision_id = uuid.UUID(previous["revision_id"])
        reactivate_deleted = True
    operation_id = document_lifecycle_operation_id(
        workspace_id=workspace.workspace_id,
        job_id=claim["job_id"],
        document_key=document_key,
        operation=lifecycle_operation,
        input_revision=operation["revision"],
    )
    repository.assert_claim_active(claim)
    try:
        async with ingestion.open_brain_for_refresh() as brain:
            result = await ingest_discovered_document(
                doc={
                    "rel_path": operation["source_path"],
                    "path": operation["path"],
                    "service": operation["service"],
                    "source_group": operation["source_group"],
                },
                brain=brain,
                tenant=ingestion.documentation_tenant(),
                workspace_id=workspace.workspace_id,
                workspace_root=workspace.root,
                max_file_bytes=config.librarian_max_file_bytes,
                input_revision=operation["revision"],
                operation_id=operation_id,
                expected_revision_id=expected_revision_id,
                reactivate_deleted=reactivate_deleted,
            )
    except ValueError as error:
        raise ForgeJobHandlerError(str(error), retryable=False) from error
    except ConfigurationError as error:
        raise ForgeJobHandlerError("brain_service_credential_invalid", retryable=False) from error
    if lifecycle_operation == "create":
        expected_outcome: DocumentLifecycleOutcome = "created"
    elif lifecycle_operation == "replace":
        expected_outcome = "replaced"
    else:
        expected_outcome = "reactivated"
    if (
        result.outcome != expected_outcome
        or result.state != "active"
        or result.previous_revision_id != expected_revision_id
        or (previous is not None and str(result.source_id) != previous["source_id"])
    ):
        raise ForgeJobHandlerError("invalid_document_lifecycle_result", retryable=False)
    repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": str(operation_id),
            "document_key": document_key,
            "input_revision": operation["revision"],
            "expected_revision_id": str(expected_revision_id) if expected_revision_id else None,
            "source_id": str(result.source_id),
            "revision_id": str(result.revision_id),
            "previous_revision_id": str(result.previous_revision_id)
            if result.previous_revision_id
            else None,
            "operation": lifecycle_operation,
            "outcome": expected_outcome,
            "state": "active",
        },
    )


def _operations(claim: ClaimedJob, workspace: LocalWorkspace) -> list[_Operation]:
    payload = claim["payload"]
    deleted: list[str]
    service: str | None
    paths: list[str] | None
    force = False
    if claim["kind"] == DOCS_REFRESH_KIND:
        payload = _strict_payload(
            claim,
            {"service", "force", "paths", "deleted_source_paths"},
        )
        service_value = payload["service"]
        paths_value = payload["paths"]
        force_value = payload["force"]
        if service_value is not None and not isinstance(service_value, str):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        service = service_value
        raw_paths = None if paths_value is None else _string_list(paths_value)
        raw_deleted = _string_list(payload["deleted_source_paths"])
        if not isinstance(force_value, bool):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        try:
            paths = _normalize_paths(raw_paths)
            deleted = _normalize_deleted(raw_deleted)
        except ForgeLabInvalidArgumentError as error:
            raise ForgeJobHandlerError("invalid_payload", retryable=False) from error
        if paths != raw_paths or deleted != raw_deleted:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        if service is not None and service not in SERVICES:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        if service is not None and paths:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        if service is None and paths_value is not None and not paths and not deleted:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        force = force_value
    elif claim["kind"] == DOCS_DELETE_KIND:
        payload = _strict_payload(claim, {"source_paths"})
        raw_deleted = _string_list(payload["source_paths"])
        try:
            deleted = _normalize_deleted(raw_deleted)
        except ForgeLabInvalidArgumentError as error:
            raise ForgeJobHandlerError("invalid_payload", retryable=False) from error
        if deleted != raw_deleted:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        service, paths = None, []
    elif claim["kind"] == DOCS_RENAME_KIND:
        payload = _strict_payload(claim, {"from_source_path", "replacement_path"})
        old = payload["from_source_path"]
        replacement = payload["replacement_path"]
        if not isinstance(old, str) or not isinstance(replacement, str):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        try:
            deleted = _normalize_deleted([old])
            paths = _normalize_paths([replacement])
        except ForgeLabInvalidArgumentError as error:
            raise ForgeJobHandlerError("invalid_payload", retryable=False) from error
        if deleted != [old] or paths != [replacement]:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        service = None
    else:
        raise ForgeJobHandlerError("invalid_kind", retryable=False)

    operations: list[_Operation] = [
        {
            "operation": "delete",
            "source_path": source_path,
            "path": "",
            "service": "",
            "source_group": "",
            "revision": f"deleted:{source_path}",
            "force": False,
        }
        for source_path in deleted
    ]
    if service is not None or paths is None or paths:
        try:
            discovered = ingestion.discover_docs_for_refresh(service, paths)
        except ValueError as error:
            raise ForgeJobHandlerError("invalid_discovery", retryable=False) from error
    else:
        discovered = []
    if paths and not discovered:
        raise ForgeJobHandlerError("no_sources", retryable=False)
    config = ingestion.get_config()
    if config.monorepo_path.resolve() != workspace.root:
        raise ForgeJobHandlerError("workspace_changed", retryable=False)
    for doc in discovered:
        _ = _trusted_source_path(workspace, doc["path"])
        revision = _source_revision(
            workspace,
            doc["rel_path"],
            max_file_bytes=config.librarian_max_file_bytes,
        )
        document_key = f"forge:{workspace.workspace_id}:{doc['rel_path']}"
        _require_source_produces_admissible_records(
            workspace,
            source_path=doc["rel_path"],
            input_revision=revision,
            document_key=document_key,
            max_file_bytes=config.librarian_max_file_bytes,
        )
        operations.append(
            {
                "operation": "upsert",
                "source_path": doc["rel_path"],
                "path": doc["path"],
                "service": doc["service"],
                "source_group": doc.get("source_group", doc["service"]),
                "revision": revision,
                "force": force,
            }
        )
    if not operations:
        raise ForgeJobHandlerError("no_sources", retryable=False)
    return operations


def register_documentation_jobs(
    registry: ForgeJobRegistry,
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
) -> None:
    async def handle(claim: ClaimedJob) -> None:
        require_local_mcp_write_contract()
        operations = await asyncio.to_thread(_operations, claim, workspace)
        total = len(operations)
        plan_encoded = json.dumps(operations, sort_keys=True, separators=(",", ":"))
        plan_digest = hashlib.sha256(plan_encoded.encode()).hexdigest()
        try:
            repository.bind_plan(claim, plan_digest=plan_digest, items_total=total)
        except ForgeJobConflictError as error:
            raise ForgeJobHandlerError("operation_set_changed", retryable=False) from error
        completed = 0
        failed = 0
        replayed_same_plan = False
        operation_index = 0
        while operation_index < len(operations):
            operation = operations[operation_index]
            try:
                repository.assert_claim_active(claim)
                if operation["operation"] == "delete":
                    await _delete_source(
                        operation["source_path"],
                        workspace,
                        claim=claim,
                        repository=repository,
                    )
                else:
                    await _upsert(
                        operation,
                        workspace,
                        claim=claim,
                        repository=repository,
                    )
                completed += 1
            except ForgeJobHandlerError as error:
                if error.error_code == "source_revision_changed":
                    latest_operations = await asyncio.to_thread(_operations, claim, workspace)
                    latest_plan_encoded = json.dumps(
                        latest_operations, sort_keys=True, separators=(",", ":")
                    )
                    latest_plan_digest = hashlib.sha256(latest_plan_encoded.encode()).hexdigest()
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
                        total = len(operations)
                        operation_index = 0
                        completed = max(completed, claim["items_completed"])
                        failed = max(failed, claim["items_failed"])
                        continue
                    return
                if error.retryable:
                    raise
                failed += 1
                repository.update_progress(
                    claim,
                    items_total=total,
                    items_completed=max(completed, claim["items_completed"]),
                    items_failed=max(failed, claim["items_failed"]),
                )
                if operation["operation"] == "delete":
                    raise
                continue
            repository.update_progress(
                claim,
                items_total=total,
                items_completed=max(completed, claim["items_completed"]),
                items_failed=max(failed, claim["items_failed"]),
            )
            operation_index += 1
        if failed:
            raise ForgeJobHandlerError("documentation_item_failed", retryable=False)
        repository.update_progress(
            claim,
            items_total=total,
            items_completed=total,
            items_failed=0,
        )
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
