"""Typed documentation producers and durable Forge job handler."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from pathlib import Path, PurePosixPath
from typing import Literal, TypedDict

from contextunity.core.sdk.payload import get_int, get_json_dict, get_str
from contextunity.core.types import JsonDict, JsonValue, is_object_list

from contextunity.forge.documentation import service as ingestion
from contextunity.forge.documentation.contracts import (
    MAX_PATH_LENGTH,
    MAX_PATHS_PER_JOB,
    DocJobResult,
    DocJobStatus,
)
from contextunity.forge.documentation.refresh import refresh_discovered_docs
from contextunity.forge.documentation.sources import (
    SERVICES,
    read_document_source_bytes,
    validate_document_source_path,
)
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
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runtime import open_job_repository, resolve_job_workspace
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract
from contextunity.forge.workspace.identity import LocalWorkspace

_MAX_DELETE_TARGETS = 1_000
_DOC_KINDS = frozenset({DOCS_REFRESH_KIND, DOCS_DELETE_KIND, DOCS_RENAME_KIND})


class _Operation(TypedDict):
    operation: Literal["upsert", "delete"]
    source_path: str
    path: str
    service: str
    source_group: str
    doc_type: str
    revision: str
    force: bool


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
            or path.suffix.lower() != ".md"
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
    return {"job_id": result["job_id"], "status": result["state"]}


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
    if normalized_service is None and not normalized_paths and not normalized_deleted:
        raise ForgeLabInvalidArgumentError(
            "Documentation refresh requires at least one source or deletion"
        )
    if normalized_service is None and normalized_paths is None:
        normalized_paths = []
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
            "error": None,
        }
    if status["kind"] not in _DOC_KINDS:
        return {
            "job_id": job_id,
            "status": "not_found",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": None,
        }
    state = "completed" if status["state"] == "succeeded" else status["state"]
    return {
        "job_id": job_id,
        "status": state,
        "files_total": status["items_total"],
        "files_completed": status["items_completed"],
        "files_failed": status["items_failed"],
        "error": status["error_code"],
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


async def _delete_source(source_path: str, workspace: LocalWorkspace) -> None:
    source = workspace.root / source_path
    if source.is_symlink() or source.exists():
        raise ForgeJobHandlerError("source_recreated", retryable=False)
    async with ingestion.open_brain_for_refresh() as brain:
        cells = await brain.query_all_cells(
            tenant_id=ingestion.documentation_tenant(),
            source_type="documentation",
            cell_kind="documentation",
            metadata_filter={"source_path": source_path},
            max_items=_MAX_DELETE_TARGETS + 1,
        )
        if len(cells) > _MAX_DELETE_TARGETS:
            raise ForgeJobHandlerError("deletion_target_limit", retryable=False)
        targets: list[JsonDict] = []
        for cell in cells:
            metadata = get_json_dict(cell, "metadata")
            cell_id = get_str(cell, "id")
            content_hash = get_str(cell, "content_hash")
            if get_str(metadata, "source_path") != source_path or not cell_id or not content_hash:
                raise ForgeJobHandlerError("invalid_documentation_target", retryable=False)
            targets.append({"cell_id": cell_id, "content_hash": content_hash})
        if not targets:
            return
        result = await brain.delete_documentation_cells(
            tenant_id=ingestion.documentation_tenant(),
            targets=targets,
        )
    if get_str(result, "status") != "deleted" or get_int(result, "deleted_count") != len(targets):
        raise ForgeJobHandlerError("documentation_delete_conflict", retryable=False)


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


async def _upsert(operation: _Operation, workspace: LocalWorkspace) -> None:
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
    async with ingestion.open_brain_for_refresh() as brain:
        stats = await refresh_discovered_docs(
            docs=[
                {
                    "rel_path": operation["source_path"],
                    "path": operation["path"],
                    "service": operation["service"],
                    "source_group": operation["source_group"],
                    "doc_type": operation["doc_type"],
                }
            ],
            force=operation["force"],
            brain=brain,
            tenant=ingestion.documentation_tenant(),
            max_file_bytes=config.librarian_max_file_bytes,
            workspace_root=workspace.root,
            expected_revision=operation["revision"],
        )
    if stats["errors"] != 0:
        raise ForgeJobHandlerError("documentation_refresh_failed", retryable=True)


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
        if service is None and paths_value is None:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        if service is None and not paths and not deleted:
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
            "doc_type": "",
            "revision": f"deleted:{source_path}",
            "force": False,
        }
        for source_path in deleted
    ]
    if service is not None or paths:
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
        operations.append(
            {
                "operation": "upsert",
                "source_path": doc["rel_path"],
                "path": doc["path"],
                "service": doc["service"],
                "source_group": doc.get("source_group", doc["service"]),
                "doc_type": doc["doc_type"],
                "revision": _source_revision(
                    workspace,
                    doc["rel_path"],
                    max_file_bytes=config.librarian_max_file_bytes,
                ),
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
        for operation in operations:
            try:
                repository.assert_claim_active(claim)
                if operation["operation"] == "delete":
                    await _delete_source(operation["source_path"], workspace)
                else:
                    await _upsert(operation, workspace)
                completed += 1
            except ForgeJobHandlerError as error:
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
