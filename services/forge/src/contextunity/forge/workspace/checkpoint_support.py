# pyright: reportPrivateUsage=false, reportUnusedFunction=false
"""Git parsing, fingerprints, receipts, and projection helpers for checkpoints."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path, PurePosixPath
from typing import Literal

from contextunity.core.exceptions import ContextUnityError
from contextunity.core.types import JsonDict, JsonValue

from contextunity.forge.documentation.contracts import MAX_PATHS_PER_JOB
from contextunity.forge.jobs.contracts import JobState
from contextunity.forge.jobs.runtime import open_job_repository

from .constants import (
    _MAX_CHECKPOINT_CONTENT_BYTES,
    _MAX_CHECKPOINT_CONTENT_FILES,
    _MAX_CHECKPOINT_FILE_BYTES,
    _SOURCE_SUFFIXES,
)
from .contracts import (
    CheckpointJob,
    SessionCheckpointReceipt,
    _ChangedPath,
    _DocumentationQueueOperation,
)
from .exceptions import (
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)
from .identity import LocalWorkspace


def _normalize_git_status_path(raw: str) -> str:
    """Validate Git path syntax without applying local-evidence read authorization."""
    path = PurePosixPath(raw)
    if not raw or "\x00" in raw or path.is_absolute() or ".." in path.parts:
        raise LocalEvidenceInvariantError("Git returned an unsafe porcelain path")
    return path.as_posix()


def _parse_git_status(data: bytes) -> list[_ChangedPath]:
    """Parse NUL-delimited porcelain v1 status without opening reported paths."""
    records = data.split(b"\0")
    changes: list[_ChangedPath] = []
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        if len(record) < 4 or record[2:3] != b" ":
            raise LocalEvidenceInvariantError("Git returned malformed porcelain status")
        try:
            status = record[:2].decode("ascii")
            path = _normalize_git_status_path(record[3:].decode("utf-8"))
        except UnicodeDecodeError as error:
            raise LocalEvidenceInvariantError("Git returned a non-UTF-8 path") from error
        original: str | None = None
        if "R" in status or "C" in status:
            if index >= len(records) or not records[index]:
                raise LocalEvidenceInvariantError("Git returned a malformed rename status")
            try:
                original = _normalize_git_status_path(records[index].decode("utf-8"))
            except UnicodeDecodeError as error:
                raise LocalEvidenceInvariantError("Git returned a non-UTF-8 rename path") from error
            index += 1
        changes.append(_ChangedPath(status=status, path=path, original_path=original))
    return changes


def _is_source_path(path: str) -> bool:
    """Return whether a changed path participates in Code Map input."""
    parts = PurePosixPath(path).parts
    return bool(
        parts
        and parts[0] in {"packages", "services", "extensions"}
        and Path(path).suffix.lower() in _SOURCE_SUFFIXES
    )


def _is_checkpoint_content_path(path: str) -> bool:
    return _is_source_path(path) or (
        path.startswith("docs/") and Path(path).suffix.lower() == ".md"
    )


def _checkpoint_changed_set_fingerprint(
    workspace: LocalWorkspace, changed_bytes: bytes, changed: list[_ChangedPath]
) -> str:
    """Hash status plus bounded content for every relevant dirty source/document path."""
    paths = sorted(
        {
            candidate
            for change in changed
            for candidate in (change.path, change.original_path)
            if candidate is not None and _is_checkpoint_content_path(candidate)
        }
    )
    if len(paths) > _MAX_CHECKPOINT_CONTENT_FILES:
        raise LocalEvidenceUnavailableError("Checkpoint changed set exceeds its file bound")
    digest = hashlib.sha256(changed_bytes)
    consumed = 0
    for relative in paths:
        digest.update(b"\0path\0" + relative.encode())
        unresolved = workspace.root / relative
        if unresolved.is_symlink():
            digest.update(b"\0symlink")
            continue
        try:
            resolved = unresolved.resolve()
            resolved.relative_to(workspace.root)
        except (OSError, ValueError) as error:
            raise LocalEvidenceUnavailableError("Checkpoint path escapes its workspace") from error
        if not resolved.is_file():
            digest.update(b"\0absent")
            continue
        before = resolved.stat()
        if before.st_size > _MAX_CHECKPOINT_FILE_BYTES:
            raise LocalEvidenceUnavailableError("Checkpoint file exceeds its byte bound")
        file_digest = hashlib.sha256()
        with resolved.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                consumed += len(chunk)
                if consumed > _MAX_CHECKPOINT_CONTENT_BYTES:
                    raise LocalEvidenceUnavailableError(
                        "Checkpoint changed content exceeds its byte bound"
                    )
                file_digest.update(chunk)
        after = resolved.stat()
        if (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
        ) != (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
        ):
            raise LocalEvidenceUnavailableError("Checkpoint source changed while hashing")
        digest.update(b"\0sha256\0" + file_digest.digest())
    return digest.hexdigest()


def _workspace_doc_path(workspace: LocalWorkspace, path: str) -> str:
    """Translate monorepo-relative documentation path to Forge queue namespace."""
    prefix = workspace.root.relative_to(workspace.workspace_root).as_posix()
    return f"{prefix}/{path}"


def _checkpoint_queue_batches(
    operations: list[_DocumentationQueueOperation],
) -> list[tuple[list[str], list[str]]]:
    """Pack operations without splitting one rename's refresh/cleanup pair."""
    batches: list[tuple[list[str], list[str]]] = []
    refresh_paths: list[str] = []
    deletion_paths: list[str] = []
    for operation in operations:
        if operation.item_count > MAX_PATHS_PER_JOB:
            raise LocalEvidenceInvariantError(
                "documentation checkpoint operation exceeds queue path limit"
            )
        if refresh_paths or deletion_paths:
            if len(refresh_paths) + len(deletion_paths) + operation.item_count > MAX_PATHS_PER_JOB:
                batches.append((refresh_paths, deletion_paths))
                refresh_paths, deletion_paths = [], []
        refresh_paths.extend(operation.paths)
        deletion_paths.extend(operation.deleted_source_paths)
    if refresh_paths or deletion_paths:
        batches.append((refresh_paths, deletion_paths))
    return batches


def _receipt_path(workspace: LocalWorkspace, fingerprint: str) -> Path:
    """Return a cache-only idempotency receipt path for one checkpoint request."""
    receipt_dir = workspace.cache_dir / "checkpoint-receipts"
    receipt_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return receipt_dir / f"{fingerprint}.json"


def _request_fingerprint(
    *,
    changed_set_fingerprint: str,
    expected_paths: set[str],
    refresh_code_map: str,
    refresh_docs: str,
    include_untracked: bool,
) -> str:
    """Key idempotency to both a changed set and its requested checkpoint policy."""
    expected_path_values: list[JsonValue] = [path for path in sorted(expected_paths)]
    request: JsonDict = {
        "changed_set_fingerprint": changed_set_fingerprint,
        "expected_paths": expected_path_values,
        "include_untracked": include_untracked,
        "refresh_code_map": refresh_code_map,
        "refresh_docs": refresh_docs,
    }
    return hashlib.sha256(
        json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _checkpoint_terminal_state(
    jobs: list[CheckpointJob], blockers: list[str]
) -> Literal["not_applicable", "pending", "succeeded", "failed", "partial", "blocked"]:
    """Project one bounded checkpoint state from its authoritative durable jobs."""
    if blockers:
        return "blocked"
    if not jobs:
        return "not_applicable"
    states = {job.state for job in jobs}
    if states & {"queued", "running"}:
        return "pending"
    if states == {"succeeded"}:
        return "succeeded"
    if "succeeded" in states:
        return "partial"
    return "failed"


def _checkpoint_job(
    workspace: LocalWorkspace,
    *,
    job_id: str,
    kind: str,
    state: JobState,
    consumer_key: str,
) -> CheckpointJob:
    """Attach an optional durable subscription without weakening enqueue authority."""
    subscription_id: str | None = None
    try:
        repository = open_job_repository(workspace)
        status = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
        kind = status["kind"]
        state = status["state"]
        subscription = repository.subscribe(
            workspace_id=workspace.workspace_id,
            job_id=job_id,
            consumer_key=consumer_key,
            ttl_seconds=300.0,
        )
        subscription_id = subscription["subscription_id"]
    except (ContextUnityError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        # The durable job remains authoritative when optional observation setup fails.
        pass
    return CheckpointJob(
        job_id=job_id,
        kind=kind,
        state=state,
        subscription_id=subscription_id,
    )


def _refresh_checkpoint_projection(
    receipt: SessionCheckpointReceipt,
    workspace: LocalWorkspace,
    *,
    consumer_key: str,
) -> SessionCheckpointReceipt:
    """Refresh reusable receipt state and renew every optional observation subscription."""
    refreshed: list[CheckpointJob] = []
    for job in receipt.jobs:
        refreshed.append(
            _checkpoint_job(
                workspace,
                job_id=job.job_id,
                kind=job.kind,
                state=job.state,
                consumer_key=consumer_key,
            )
        )
    by_job_id = {job.job_id: job for job in refreshed}
    code_map_job = (
        by_job_id.get(receipt.code_map.job_id) if receipt.code_map.job_id is not None else None
    )
    code_map = receipt.code_map.model_copy(
        update={
            "subscription_id": (code_map_job.subscription_id if code_map_job is not None else None)
        }
    )
    documentation = receipt.documentation.model_copy(
        update={
            "subscription_ids": [
                job.subscription_id
                for job_id in receipt.documentation.job_ids
                if (job := by_job_id.get(job_id)) is not None and job.subscription_id is not None
            ]
        }
    )
    return receipt.model_copy(
        update={
            "reused": True,
            "code_map": code_map,
            "documentation": documentation,
            "jobs": refreshed,
            "terminal_state": _checkpoint_terminal_state(refreshed, receipt.blockers),
        }
    )


def _failure_blocker(boundary: str, error: BaseException) -> str:
    """Return sanitized operational failure evidence without leaking source payloads."""
    if isinstance(error, ContextUnityError):
        error_code = error.code
    elif isinstance(error, (OSError, RuntimeError, sqlite3.Error)):
        error_code = LocalEvidenceUnavailableError.code
    else:
        error_code = LocalEvidenceInvariantError.code
    return f"{boundary} failed: {error_code}"


def _load_receipt(path: Path) -> SessionCheckpointReceipt | None:
    """Load one prior complete receipt; ignore corrupt disposable cache data."""
    try:
        return SessionCheckpointReceipt.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _store_receipt(path: Path, receipt: SessionCheckpointReceipt) -> None:
    """Atomically persist an idempotency receipt under the private cache root."""
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        handle.write(receipt.model_dump_json())
        temporary = Path(handle.name)
    temporary.chmod(0o600)
    temporary.replace(path)
