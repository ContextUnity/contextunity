# pyright: reportPrivateUsage=false
"""Bounded selection and durable admission helpers for session checkpoints."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from contextunity.core.exceptions import ContextUnityError
from contextunity.core.types import is_object_dict

from contextunity.forge.documentation.jobs import enqueue_doc_refresh_job as enqueue_doc_refresh
from contextunity.forge.documentation.sources import (
    DOCUMENT_SOURCE_EXTENSIONS,
    validate_document_source_path,
)
from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    DOCS_REFRESH_KIND,
    TERMINAL_JOB_STATES,
    JobState,
)
from contextunity.forge.jobs.runtime import open_job_repository

from . import checkpoint_job_admission as _checkpoint_job_admission
from .checkpoint_support import (
    _checkpoint_changed_set_fingerprint,
    _checkpoint_queue_batches,
    _failure_blocker,
    _is_source_path,
    _parse_git_status,
    _workspace_doc_path,
)
from .code_map_service import _enqueue_code_map_refresh
from .constants import (
    _MAX_CHECKPOINT_EXPECTED_PATHS,
    _MAX_CHECKPOINT_GIT_BYTES,
    _MAX_CHECKPOINT_PATH_CHARS,
)
from .contracts import (
    CheckpointCodeMap,
    CheckpointDocumentation,
    CheckpointJob,
    _ChangedPath,
    _DocumentationQueueOperation,
)
from .exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
)
from .identity import LocalWorkspace, normalize_relative_path, run_git


@dataclass(frozen=True)
class CheckpointSelection:
    changed: list[_ChangedPath]
    changed_set_fingerprint: str
    selected_paths: list[str]
    unowned_paths: list[str]


@dataclass(frozen=True)
class DocumentationPlan:
    paths: list[str]
    deleted_source_paths: list[str]
    operations: list[_DocumentationQueueOperation]


@dataclass(frozen=True)
class _DocumentationEnqueueReceipt:
    job_id: str
    state: JobState
    sequence: int
    revision: str


def _is_indexable_document_path(path: str, selected: set[str]) -> bool:
    if path not in selected or Path(path).suffix.lower() not in DOCUMENT_SOURCE_EXTENSIONS:
        return False
    try:
        validate_document_source_path(path)
    except ValueError:
        return False
    return True


def validate_expected_paths(expected_paths: list[str] | None) -> set[str]:
    values = expected_paths or []
    if len(values) > _MAX_CHECKPOINT_EXPECTED_PATHS or any(
        len(path) > _MAX_CHECKPOINT_PATH_CHARS for path in values
    ):
        raise LocalEvidenceInvalidArgumentError(
            "expected_paths exceeds the bounded checkpoint allowlist"
        )
    return {
        normalize_relative_path(path, allow_secret_source_namespace=_is_source_path(path))
        for path in values
    }


def collect_checkpoint_selection(
    workspace: LocalWorkspace,
    *,
    expected: set[str],
    include_untracked: bool,
) -> CheckpointSelection:
    status_args = [
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all" if include_untracked else "--untracked-files=no",
    ]
    changed_bytes = run_git(
        workspace.root,
        *status_args,
        max_output_bytes=_MAX_CHECKPOINT_GIT_BYTES,
    )
    changed = _parse_git_status(changed_bytes)
    fingerprint = _checkpoint_changed_set_fingerprint(workspace, changed_bytes, changed)
    all_paths = sorted(
        {
            candidate
            for change in changed
            for candidate in (change.path, change.original_path)
            if candidate is not None
        }
    )
    return CheckpointSelection(
        changed=changed,
        changed_set_fingerprint=fingerprint,
        selected_paths=[path for path in all_paths if not expected or path in expected],
        unowned_paths=[path for path in all_paths if expected and path not in expected],
    )


def _admit_checkpoint_job(
    workspace: LocalWorkspace,
    *,
    job_id: str,
    kind: str,
    consumer_key: str,
    sequence: int | None = None,
    revision: str | None = None,
) -> CheckpointJob:
    _checkpoint_job_admission.open_job_repository = open_job_repository
    return _checkpoint_job_admission.admit_checkpoint_job(
        workspace,
        job_id=job_id,
        kind=kind,
        consumer_key=consumer_key,
        sequence=sequence,
        revision=revision,
    )


def queue_checkpoint_code_map(
    workspace: LocalWorkspace,
    *,
    selected_paths: list[str],
    refresh_code_map: Literal["auto", "force", "skip"],
    consumer_key: str,
) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
    source_changed = any(_is_source_path(path) for path in selected_paths)
    if refresh_code_map == "skip" or (not source_changed and refresh_code_map == "auto"):
        return CheckpointCodeMap(status="skipped"), [], []
    try:
        queued: object = _enqueue_code_map_refresh(workspace, force=refresh_code_map == "force")
        if not is_object_dict(queued):
            raise LocalEvidenceInvariantError("Code Map queue returned a non-object result")
        job_id = queued.get("job_id")
        state = queued.get("state")
        deduplicated = queued.get("deduplicated")
        sequence = queued.get("sequence")
        revision = queued.get("revision")
        if (
            not isinstance(job_id, str)
            or not job_id
            or state not in {"queued", "running"}
            or not isinstance(deduplicated, bool)
            or not isinstance(sequence, int)
            or isinstance(sequence, bool)
            or sequence < 1
            or not isinstance(revision, str)
            or not revision
        ):
            raise LocalEvidenceInvariantError("Code Map queue returned an invalid receipt")
        job = _admit_checkpoint_job(
            workspace,
            job_id=job_id,
            kind=CODE_MAP_REFRESH_KIND,
            consumer_key=consumer_key,
            sequence=sequence,
            revision=revision,
        )
    except (ContextUnityError, OSError, sqlite3.Error) as error:
        return (
            CheckpointCodeMap(status="blocked"),
            [],
            [_failure_blocker("Code Map refresh", error)],
        )
    return (
        CheckpointCodeMap(
            status="queued",
            job_id=job.job_id,
            subscription_id=job.subscription_id,
        ),
        [job],
        [],
    )


def _plan_changed_document(
    workspace: LocalWorkspace,
    change: _ChangedPath,
    selected: set[str],
) -> tuple[str | None, tuple[str, ...], _DocumentationQueueOperation | None]:
    path = change.path
    is_current_doc = _is_indexable_document_path(path, selected)
    original_path = change.original_path
    is_renamed_doc = (
        "R" in change.status
        and original_path is not None
        and _is_indexable_document_path(original_path, selected)
    )
    current_path: str | None = None
    current_deleted = False
    if is_current_doc:
        current = workspace.root / path
        if current.is_file() and not current.is_symlink():
            current_path = _workspace_doc_path(workspace, path)
        else:
            current_deleted = True
    deleted = (
        *((path,) if current_deleted else ()),
        *((original_path,) if is_renamed_doc and original_path is not None else ()),
    )
    if current_path is None and not deleted:
        return None, (), None
    return (
        current_path,
        deleted,
        _DocumentationQueueOperation(
            paths=(current_path,) if current_path is not None else (),
            deleted_source_paths=deleted,
        ),
    )


def plan_checkpoint_documentation(
    workspace: LocalWorkspace,
    *,
    changed: list[_ChangedPath],
    selected_paths: list[str],
) -> DocumentationPlan:
    paths: list[str] = []
    deleted: list[str] = []
    operations: list[_DocumentationQueueOperation] = []
    selected = set(selected_paths)
    for change in changed:
        path, removed, operation = _plan_changed_document(workspace, change, selected)
        if path is not None:
            paths.append(path)
        deleted.extend(removed)
        if operation is not None:
            operations.append(operation)
    return DocumentationPlan(
        paths=sorted(set(paths)),
        deleted_source_paths=sorted(set(deleted)),
        operations=operations,
    )


def _enqueue_documentation_batch(
    *,
    workspace: LocalWorkspace,
    refresh_batch: list[str],
    deletion_batch: list[str],
) -> _DocumentationEnqueueReceipt:
    queued: object = enqueue_doc_refresh(
        paths=refresh_batch,
        deleted_source_paths=deletion_batch,
        workspace=workspace,
    )
    if not is_object_dict(queued):
        raise LocalEvidenceInvariantError("documentation queue returned a non-object result")
    job_id = queued.get("job_id")
    status = queued.get("status")
    sequence = queued.get("sequence")
    revision = queued.get("revision")
    if (
        not isinstance(job_id, str)
        or not job_id
        or status not in {"queued", "running", *TERMINAL_JOB_STATES}
        or status == "superseded"
        or not isinstance(sequence, int)
        or isinstance(sequence, bool)
        or sequence < 1
        or not isinstance(revision, str)
        or not revision
    ):
        raise LocalEvidenceInvariantError("documentation queue did not accept the refresh")
    return _DocumentationEnqueueReceipt(
        job_id=job_id,
        state=cast(JobState, status),
        sequence=sequence,
        revision=revision,
    )


def queue_checkpoint_documentation(
    workspace: LocalWorkspace,
    *,
    plan: DocumentationPlan,
    refresh_docs: Literal["auto", "skip"],
    consumer_key: str,
) -> tuple[CheckpointDocumentation, list[CheckpointJob], list[str]]:
    if refresh_docs == "skip" or (not plan.paths and not plan.deleted_source_paths):
        return (
            CheckpointDocumentation(
                status="skipped",
                paths=plan.paths,
                deleted_source_paths=plan.deleted_source_paths,
            ),
            [],
            [],
        )
    job_ids: list[str] = []
    jobs: list[CheckpointJob] = []
    for refresh_batch, deletion_batch in _checkpoint_queue_batches(plan.operations):
        try:
            queued = _enqueue_documentation_batch(
                workspace=workspace,
                refresh_batch=refresh_batch,
                deletion_batch=deletion_batch,
            )
            job_id = queued.job_id
            job = _admit_checkpoint_job(
                workspace,
                job_id=job_id,
                kind=DOCS_REFRESH_KIND,
                consumer_key=consumer_key,
                sequence=queued.sequence,
                revision=queued.revision,
            )
        except (ContextUnityError, OSError, sqlite3.Error) as error:
            return (
                CheckpointDocumentation(
                    status="blocked",
                    paths=plan.paths,
                    deleted_source_paths=plan.deleted_source_paths,
                    job_ids=job_ids,
                ),
                jobs,
                [_failure_blocker("Documentation queue refresh", error)],
            )
        job_ids.append(job_id)
        jobs.append(job)
    return (
        CheckpointDocumentation(
            status="queued",
            paths=plan.paths,
            deleted_source_paths=plan.deleted_source_paths,
            job_ids=job_ids,
            subscription_ids=[
                job.subscription_id for job in jobs if job.subscription_id is not None
            ],
        ),
        jobs,
        [],
    )


__all__ = [
    "CheckpointSelection",
    "collect_checkpoint_selection",
    "plan_checkpoint_documentation",
    "queue_checkpoint_code_map",
    "queue_checkpoint_documentation",
    "validate_expected_paths",
]
