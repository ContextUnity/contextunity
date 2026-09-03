"""Brain lifecycle effects for an already planned documentation operation."""

from __future__ import annotations

import hashlib
import os
import uuid
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol, TypedDict

from contextunity.core.cell_source import (
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentSourceRef,
)
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError

from contextunity.forge.documentation import service as ingestion
from contextunity.forge.documentation.lifecycle import (
    document_lifecycle_operation_id,
    receipt_completes_operation,
)
from contextunity.forge.documentation.normalization import normalize_document_records
from contextunity.forge.documentation.refresh import DocumentIngestClient
from contextunity.forge.documentation.sources import DiscoveredDoc, read_document_source_bytes
from contextunity.forge.jobs.contracts import (
    ClaimedJob,
    DocumentLifecycleOperation,
    DocumentLifecycleOutcome,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.identity import LocalWorkspace


class DocumentOperation(TypedDict):
    """One validated source effect selected by a documentation job."""

    operation: Literal["upsert", "delete"]
    source_path: str
    path: str
    service: str
    source_group: str
    revision: str
    force: bool


class DocumentIngestFunction(Protocol):
    """Typed boundary injected by the job composition owner."""

    async def __call__(
        self,
        *,
        doc: DiscoveredDoc,
        brain: DocumentIngestClient,
        tenant: str,
        workspace_id: str,
        workspace_root: Path,
        max_file_bytes: int,
        input_revision: str,
        operation_id: uuid.UUID,
        expected_revision_id: uuid.UUID | None,
        reactivate_deleted: bool,
    ) -> CellSourceResult: ...


def source_revision(workspace: LocalWorkspace, source_path: str, *, max_file_bytes: int) -> str:
    """Hash the admitted source bytes or classify an invalid source boundary."""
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


def require_source_produces_admissible_records(
    workspace: LocalWorkspace,
    *,
    source_path: str,
    input_revision: str,
    document_key: str,
    max_file_bytes: int,
) -> None:
    """Reject source bytes that cannot be normalized before contacting Brain."""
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


def trusted_source_path(workspace: LocalWorkspace, raw: str) -> Path:
    """Resolve one source only when every component remains within the workspace."""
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


def _retryable_brain_error(error: PlatformServiceError) -> bool:
    import grpc

    cause = error.__cause__
    return isinstance(cause, grpc.RpcError) and cause.code() in {
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
    }


def classify_brain_ingest_error(error: PlatformServiceError) -> ForgeJobHandlerError:
    if error.details.get("upstream_error_code") == "BRAIN_STALE_SOURCE_REVISION":
        return ForgeJobHandlerError("brain_stale_source_revision", retryable=False)
    return ForgeJobHandlerError(
        "documentation_brain_ingest_failed",
        retryable=_retryable_brain_error(error),
    )


async def delete_source(
    source_path: str,
    workspace: LocalWorkspace,
    *,
    claim: ClaimedJob,
    repository: ForgeJobRepository,
    effect_authority: Callable[[], None] | None = None,
) -> None:
    """Delete one previously receipted source with the recorded Brain revision."""
    _require_deleted_source_absent(workspace, source_path)
    document_key = f"forge:{workspace.workspace_id}:{source_path}"
    active = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    if active is not None and receipt_completes_operation(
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
            if effect_authority is not None:
                effect_authority()
            result = await brain.delete_document(
                command=DeleteCellSourceCommand(
                    operation_id=operation_id,
                    subject=CellSourceSubject(tenant_id=ingestion.documentation_tenant()),
                    source=DocumentSourceRef(source_path=source_path),
                    scope_path="workspace." + workspace.workspace_id.replace("-", "_"),
                    expected_revision_id=uuid.UUID(active["revision_id"]),
                )
            )
    except ConfigurationError as error:
        raise ForgeJobHandlerError("brain_service_credential_invalid", retryable=False) from error
    except PlatformServiceError as error:
        raise classify_brain_ingest_error(error) from error
    if (
        result.outcome != "deleted"
        or result.state != "deleted"
        or str(result.source_id) != active["source_id"]
        or result.previous_revision_id != uuid.UUID(active["revision_id"])
    ):
        raise ForgeJobHandlerError("invalid_document_lifecycle_delete_result", retryable=False)
    if effect_authority is not None:
        effect_authority()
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


async def upsert(
    operation: DocumentOperation,
    workspace: LocalWorkspace,
    *,
    claim: ClaimedJob,
    repository: ForgeJobRepository,
    ingest_document: DocumentIngestFunction,
    effect_authority: Callable[[], None] | None = None,
) -> None:
    """Create, replace, or reactivate one source and persist only accepted results."""
    config = ingestion.get_config()
    path = trusted_source_path(workspace, operation["path"])
    expected_path = workspace.root.joinpath(*PurePosixPath(operation["source_path"]).parts)
    if path != expected_path:
        raise ForgeJobHandlerError("invalid_source", retryable=False)
    if (
        source_revision(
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
        and receipt_completes_operation(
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
            if effect_authority is not None:
                effect_authority()
            result = await ingest_document(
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
    except PlatformServiceError as error:
        raise classify_brain_ingest_error(error) from error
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
    if effect_authority is not None:
        effect_authority()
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
