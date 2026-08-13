"""Validated documentation job payloads and immutable source operation plans."""

from __future__ import annotations

from pathlib import PurePosixPath

from contextunity.core.types import JsonDict, JsonValue, is_object_list

from contextunity.forge.documentation import service as ingestion
from contextunity.forge.documentation.execution import (
    DocumentOperation,
    require_source_produces_admissible_records,
    source_revision,
    trusted_source_path,
)
from contextunity.forge.documentation.sources import (
    DOCUMENT_SOURCE_EXTENSIONS,
    SERVICES,
    validate_document_source_path,
)
from contextunity.forge.jobs.contracts import (
    DOCS_DELETE_KIND,
    DOCS_REFRESH_KIND,
    DOCS_RENAME_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.workspace.identity import LocalWorkspace

from .contracts import MAX_PATH_LENGTH, MAX_PATHS_PER_JOB


def normalize_paths(paths: list[str] | None) -> list[str] | None:
    """Normalize bounded, admissible workspace-relative refresh paths."""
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


def normalize_deleted(source_paths: list[str] | None) -> list[str]:
    """Normalize bounded, admissible deletion targets."""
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


def json_strings(values: list[str]) -> list[JsonValue]:
    """Lift validated path strings into the repository JSON payload layer."""
    return [value for value in values]


def _strict_payload(claim: ClaimedJob, expected: set[str]) -> JsonDict:
    payload = claim["payload"]
    if set(payload) != expected:
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    return payload


def _string_list(value: object) -> list[str]:
    if not is_object_list(value):
        raise ForgeJobHandlerError("invalid_payload", retryable=False)
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        result.append(item)
    return result


def operations(claim: ClaimedJob, workspace: LocalWorkspace) -> list[DocumentOperation]:
    """Build the fenced source-effect plan for one claimed documentation job."""
    payload = claim["payload"]
    deleted: list[str]
    service: str | None
    paths: list[str] | None
    force = False
    if claim["kind"] == DOCS_REFRESH_KIND:
        payload = _strict_payload(claim, {"service", "force", "paths", "deleted_source_paths"})
        service_value, paths_value, force_value = (
            payload["service"],
            payload["paths"],
            payload["force"],
        )
        if service_value is not None and not isinstance(service_value, str):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        if not isinstance(force_value, bool):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        service = service_value
        raw_paths = None if paths_value is None else _string_list(paths_value)
        raw_deleted = _string_list(payload["deleted_source_paths"])
        try:
            paths, deleted = normalize_paths(raw_paths), normalize_deleted(raw_deleted)
        except ForgeLabInvalidArgumentError as error:
            raise ForgeJobHandlerError("invalid_payload", retryable=False) from error
        if (
            paths != raw_paths
            or deleted != raw_deleted
            or (service is not None and service not in SERVICES)
        ):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        if (service is not None and paths) or (
            service is None and paths_value is not None and not paths and not deleted
        ):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        force = force_value
    elif claim["kind"] == DOCS_DELETE_KIND:
        raw_deleted = _string_list(_strict_payload(claim, {"source_paths"})["source_paths"])
        try:
            deleted = normalize_deleted(raw_deleted)
        except ForgeLabInvalidArgumentError as error:
            raise ForgeJobHandlerError("invalid_payload", retryable=False) from error
        if deleted != raw_deleted:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        service, paths = None, []
    elif claim["kind"] == DOCS_RENAME_KIND:
        payload = _strict_payload(claim, {"from_source_path", "replacement_path"})
        old, replacement = payload["from_source_path"], payload["replacement_path"]
        if not isinstance(old, str) or not isinstance(replacement, str):
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        try:
            deleted, paths = normalize_deleted([old]), normalize_paths([replacement])
        except ForgeLabInvalidArgumentError as error:
            raise ForgeJobHandlerError("invalid_payload", retryable=False) from error
        if deleted != [old] or paths != [replacement]:
            raise ForgeJobHandlerError("invalid_payload", retryable=False)
        service = None
    else:
        raise ForgeJobHandlerError("invalid_kind", retryable=False)
    result: list[DocumentOperation] = [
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
        trusted_source_path(workspace, doc["path"])
        revision = source_revision(
            workspace, doc["rel_path"], max_file_bytes=config.librarian_max_file_bytes
        )
        require_source_produces_admissible_records(
            workspace,
            source_path=doc["rel_path"],
            input_revision=revision,
            document_key=f"forge:{workspace.workspace_id}:{doc['rel_path']}",
            max_file_bytes=config.librarian_max_file_bytes,
        )
        result.append(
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
    if not result:
        raise ForgeJobHandlerError("no_sources", retryable=False)
    return result
