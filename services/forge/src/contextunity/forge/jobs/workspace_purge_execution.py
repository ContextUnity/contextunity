"""Immutable purge-plan execution against one admitted orphan workspace."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import NotRequired, TypedDict

from contextunity.core.cell_source import (
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentSourceRef,
)
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError

from contextunity.forge.documentation import service as ingestion
from contextunity.forge.documentation.refresh import document_workspace_scope
from contextunity.forge.documentation.sources import (
    DOCUMENT_SOURCE_EXTENSIONS,
    validate_document_source_path,
)
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import (
    CommonDirectoryIdentity,
    LocalWorkspace,
    workspace_lock,
)

from .contracts import (
    WORKSPACE_PURGE_KIND,
    ClaimedJob,
    WorkspacePurgePlanItem,
)
from .errors import ForgeJobCapacityError, ForgeJobConflictError, ForgeJobHandlerError
from .registry import ForgeJobRegistry
from .repository import ForgeJobRepository
from .repository_contract import validate_text
from .repository_purge_inventory import (
    validate_workspace_purge_plan,
)

PURGE_TOTAL_DEADLINE_SECONDS = 60.0
PURGE_RPC_DEADLINE_SECONDS = 15.0


class AdmittedOrphanWorkspace(TypedDict):
    """The service-bound identity an execution may affect."""

    workspace_id: str
    root: str
    common_dir: str
    common_dir_device: int
    common_dir_inode: int
    cache_dir: str
    cache_dir_device: NotRequired[int]
    cache_dir_inode: NotRequired[int]
    instance_token: str
    fenced_cache_dir: NotRequired[str]
    fenced_cache_fd: NotRequired[int]


type OrphanRevalidator = Callable[[AdmittedOrphanWorkspace], None]
type WriteGuard = Callable[[], object]


def _require_uninterrupted(*, deadline: float, cancelled: Callable[[], bool] | None) -> None:
    if time.monotonic() >= deadline or (cancelled is not None and cancelled()):
        raise ForgeJobHandlerError("workspace_purge_request_interrupted", retryable=True)


def _guard(guard: WriteGuard | None) -> None:
    if guard is not None:
        guard()


def validate_admitted_orphan(
    target: AdmittedOrphanWorkspace, *, require_cache: bool = True
) -> AdmittedOrphanWorkspace:
    workspace_id = validate_text(target["workspace_id"], label="workspace ID", maximum=64)
    root = Path(validate_text(target["root"], label="workspace root", maximum=4096))
    common_dir = Path(
        validate_text(target["common_dir"], label="workspace common directory", maximum=4096)
    )
    cache_dir = Path(
        validate_text(target["cache_dir"], label="workspace cache directory", maximum=4096)
    )
    if (
        not root.is_absolute()
        or not common_dir.is_absolute()
        or not cache_dir.is_absolute()
        or root.is_symlink()
        or common_dir.is_symlink()
        or cache_dir.is_symlink()
        or cache_dir.name != workspace_id
        or not target["instance_token"]
        or len(target["instance_token"]) > 256
    ):
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    try:
        common = common_dir.stat()
        cache = cache_dir.stat() if require_cache else None
    except OSError as error:
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False) from error
    invalid_cache = require_cache and (cache is None or not cache_dir.is_dir())
    invalid_common = (common.st_dev, common.st_ino) != (
        target["common_dir_device"],
        target["common_dir_inode"],
    )
    if invalid_cache or invalid_common:
        raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    if require_cache:
        assert cache is not None
        expected_cache = (
            target.get("cache_dir_device", cache.st_dev),
            target.get("cache_dir_inode", cache.st_ino),
        )
        if (cache.st_dev, cache.st_ino) != expected_cache:
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
    admitted: AdmittedOrphanWorkspace = {
        "workspace_id": workspace_id,
        "root": str(root.resolve(strict=False)),
        "common_dir": str(common_dir.resolve(strict=True)),
        "common_dir_device": common.st_dev,
        "common_dir_inode": common.st_ino,
        "cache_dir": str(cache_dir.resolve(strict=require_cache)),
        "instance_token": target["instance_token"],
    }
    if require_cache:
        assert cache is not None
        admitted["cache_dir_device"] = target.get("cache_dir_device", cache.st_dev)
        admitted["cache_dir_inode"] = target.get("cache_dir_inode", cache.st_ino)
    elif "cache_dir_device" in target and "cache_dir_inode" in target:
        admitted["cache_dir_device"] = target["cache_dir_device"]
        admitted["cache_dir_inode"] = target["cache_dir_inode"]
    if "fenced_cache_dir" in target:
        cache_device = admitted.get("cache_dir_device")
        cache_inode = admitted.get("cache_dir_inode")
        if cache_device is None or cache_inode is None:
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
        fenced = Path(target["fenced_cache_dir"])
        try:
            metadata = fenced.stat()
        except OSError as error:
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False) from error
        valid_fence = fenced.is_absolute() and fenced.is_dir()
        if not valid_fence or (metadata.st_dev, metadata.st_ino) != (cache_device, cache_inode):
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
        admitted["fenced_cache_dir"] = str(fenced)
        fenced_fd = target.get("fenced_cache_fd")
        if fenced_fd is None or fenced_fd < 0:
            raise ForgeJobHandlerError("workspace_target_invalid", retryable=False)
        admitted["fenced_cache_fd"] = fenced_fd
    return admitted


def _source_path(receipt: WorkspacePurgePlanItem, *, workspace_id: str) -> str:
    prefix = f"forge:{workspace_id}:"
    path = receipt["document_key"].removeprefix(prefix)
    if (
        path == receipt["document_key"]
        or Path(path).suffix.lower() not in DOCUMENT_SOURCE_EXTENSIONS
    ):
        raise ForgeJobHandlerError("invalid_document_lifecycle_receipt", retryable=False)
    try:
        validate_document_source_path(path)
    except ValueError as error:
        raise ForgeJobHandlerError("invalid_document_lifecycle_receipt", retryable=False) from error
    return path


def _persisted_delete_matches_plan(
    item: WorkspacePurgePlanItem, *, claim: ClaimedJob, repository: ForgeJobRepository
) -> bool:
    try:
        persisted = repository.document_lifecycle_receipt_for_operation(
            operation_id=item["operation_id"]
        )
    except ForgeJobConflictError as error:
        raise ForgeJobHandlerError("workspace_purge_plan_conflict", retryable=False) from error
    if persisted is None:
        return False
    actual = (
        persisted["operation_id"],
        persisted["operation"],
        persisted["outcome"],
        persisted["state"],
        persisted["workspace_id"],
        persisted["job_id"],
        persisted["document_key"],
        persisted["input_revision"],
        persisted["expected_revision_id"],
        persisted["source_id"],
        persisted["previous_revision_id"],
    )
    expected = (
        item["operation_id"],
        "delete",
        "deleted",
        "deleted",
        claim["workspace_id"],
        claim["job_id"],
        item["document_key"],
        item["input_revision"],
        item["revision_id"],
        item["source_id"],
        item["revision_id"],
    )
    if actual != expected or persisted["revision_id"] == item["revision_id"]:
        raise ForgeJobHandlerError("workspace_purge_plan_conflict", retryable=False)
    return True


def _retryable_brain_error(error: Exception) -> bool:
    if not isinstance(error, PlatformServiceError):
        return False
    import grpc

    cause = error.__cause__
    return isinstance(cause, grpc.RpcError) and cause.code() in {
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
    }


async def _delete(
    item: WorkspacePurgePlanItem,
    *,
    claim: ClaimedJob,
    repository: ForgeJobRepository,
    revalidate: Callable[[], None],
    guard: WriteGuard | None,
    deadline: float,
    cancelled: Callable[[], bool] | None,
) -> None:
    if _persisted_delete_matches_plan(item, claim=claim, repository=repository):
        return
    _require_uninterrupted(deadline=deadline, cancelled=cancelled)
    revalidate()
    _guard(guard)
    repository.assert_claim_active(claim)
    try:
        timeout = min(PURGE_RPC_DEADLINE_SECONDS, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError
        async with asyncio.timeout(timeout):
            async with ingestion.open_brain_for_refresh() as brain:
                _require_uninterrupted(deadline=deadline, cancelled=cancelled)
                _guard(guard)
                result = await brain.delete_document(
                    command=DeleteCellSourceCommand(
                        operation_id=uuid.UUID(item["operation_id"]),
                        subject=CellSourceSubject(tenant_id=ingestion.documentation_tenant()),
                        source=DocumentSourceRef(
                            source_path=_source_path(item, workspace_id=claim["workspace_id"])
                        ),
                        scope_path=document_workspace_scope(claim["workspace_id"]),
                        expected_revision_id=uuid.UUID(item["revision_id"]),
                    )
                )
    except TimeoutError as error:
        raise ForgeJobHandlerError("workspace_purge_rpc_timeout", retryable=True) from error
    except ConfigurationError as error:
        raise ForgeJobHandlerError("brain_service_credential_invalid", retryable=False) from error
    except Exception as error:
        raise ForgeJobHandlerError(
            "workspace_purge_brain_delete_failed", retryable=_retryable_brain_error(error)
        ) from error
    _require_uninterrupted(deadline=deadline, cancelled=cancelled)
    _guard(guard)
    if (
        result.outcome != "deleted"
        or result.state != "deleted"
        or str(result.source_id) != item["source_id"]
        or result.revision_id == uuid.UUID(item["revision_id"])
        or result.previous_revision_id != uuid.UUID(item["revision_id"])
    ):
        raise ForgeJobHandlerError("invalid_document_lifecycle_delete_result", retryable=False)
    revalidate()
    repository.assert_claim_active(claim)
    repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            **item,
            "expected_revision_id": item["revision_id"],
            "revision_id": str(result.revision_id),
            "previous_revision_id": item["revision_id"],
            "operation": "delete",
            "outcome": "deleted",
            "state": "deleted",
        },
    )


async def execute_workspace_purge(
    claim: ClaimedJob,
    *,
    repository: ForgeJobRepository,
    target: AdmittedOrphanWorkspace,
    revalidate_orphan: OrphanRevalidator,
    write_guard: WriteGuard | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    """Apply only the immutable plan already persisted in this job row."""
    if claim["kind"] != WORKSPACE_PURGE_KIND:
        raise ForgeJobHandlerError("invalid_workspace_purge_job", retryable=False)
    target = validate_admitted_orphan(target)
    if claim["workspace_id"] != target["workspace_id"]:
        raise ForgeJobHandlerError("workspace_target_mismatch", retryable=False)
    digest, plan = validate_workspace_purge_plan(
        claim["payload"],
        workspace_id=target["workspace_id"],
        instance_token=target["instance_token"],
    )
    deadline = time.monotonic() + PURGE_TOTAL_DEADLINE_SECONDS

    def revalidate() -> None:
        try:
            revalidate_orphan(target)
        except ForgeJobHandlerError:
            raise
        except LocalEvidenceUnavailableError as error:
            raise ForgeJobHandlerError("orphan_revalidation_unavailable", retryable=True) from error
        except Exception as error:
            raise ForgeJobHandlerError("orphan_revalidation_failed", retryable=False) from error

    _require_uninterrupted(deadline=deadline, cancelled=cancelled)
    _guard(write_guard)
    revalidate()
    workspace = LocalWorkspace(
        root=Path(target["root"]),
        workspace_root=Path(target["root"]).parent,
        cache_dir=Path(target.get("fenced_cache_dir", target["cache_dir"])),
        workspace_id=target["workspace_id"],
        common_dir=Path(target["common_dir"]),
        common_dir_identity=CommonDirectoryIdentity(
            path=Path(target["common_dir"]),
            device=target["common_dir_device"],
            inode=target["common_dir_inode"],
        ),
        instance_token=target["instance_token"],
    )
    try:
        with workspace_lock(workspace, directory_fd=target.get("fenced_cache_fd")):
            revalidate()
            repository.bind_plan(claim, plan_digest=digest, items_total=len(plan))
            completed = sum(
                _persisted_delete_matches_plan(item, claim=claim, repository=repository)
                for item in plan
            )
            if claim["items_completed"] > completed:
                raise ForgeJobHandlerError("workspace_purge_plan_conflict", retryable=False)
            repository.update_progress(
                claim,
                items_total=len(plan),
                items_completed=completed,
                items_failed=claim["items_failed"],
            )
            for item in plan:
                if _persisted_delete_matches_plan(item, claim=claim, repository=repository):
                    continue
                await _delete(
                    item,
                    claim=claim,
                    repository=repository,
                    revalidate=revalidate,
                    guard=write_guard,
                    deadline=deadline,
                    cancelled=cancelled,
                )
                completed += 1
                repository.update_progress(
                    claim,
                    items_total=len(plan),
                    items_completed=completed,
                    items_failed=claim["items_failed"],
                )
            if repository.latest_active_document_lifecycle_receipts(
                workspace_id=claim["workspace_id"]
            ) or not all(
                _persisted_delete_matches_plan(item, claim=claim, repository=repository)
                for item in plan
            ):
                raise ForgeJobHandlerError("workspace_purge_plan_conflict", retryable=False)
            _require_uninterrupted(deadline=deadline, cancelled=cancelled)
            revalidate()
            _guard(write_guard)
            repository.complete(claim, result_code="workspace_purged")
    except ForgeJobCapacityError as error:
        raise ForgeJobHandlerError("workspace_purge_inventory_exceeded", retryable=False) from error


def register_workspace_purge_job(
    registry: ForgeJobRegistry,
    repository: ForgeJobRepository,
    *,
    target: AdmittedOrphanWorkspace,
    revalidate_orphan: OrphanRevalidator,
    write_guard: WriteGuard | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    async def handle(claim: ClaimedJob) -> None:
        await execute_workspace_purge(
            claim,
            repository=repository,
            target=target,
            revalidate_orphan=revalidate_orphan,
            write_guard=write_guard,
            cancelled=cancelled,
        )

    registry.register(WORKSPACE_PURGE_KIND, handle)


__all__ = (
    "AdmittedOrphanWorkspace",
    "PURGE_TOTAL_DEADLINE_SECONDS",
    "WriteGuard",
    "execute_workspace_purge",
    "register_workspace_purge_job",
    "validate_admitted_orphan",
)
