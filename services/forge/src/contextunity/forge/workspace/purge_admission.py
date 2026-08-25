"""Worker-fence and tracked-store admission for one orphan workspace purge."""

from __future__ import annotations

import os
from pathlib import Path

from contextunity.forge.jobs.errors import ForgeJobStorageError
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock, worker_lock_path

from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from .worktree_contracts import LocalWorkspace


def acquire_purge_worker_fence(cache_dir: Path) -> ForgeWorkerLock:
    """Fail closed unless this purge owns the target generation's worker fence."""
    fence = ForgeWorkerLock(
        worker_lock_path(cache_dir), owner_contract="mcp-purge", preserve_provenance=True
    )
    try:
        acquired = fence.try_acquire()
    except OSError as error:
        raise LocalEvidenceInvalidArgumentError("purge worker fence is invalid") from error
    if not acquired:
        raise LocalEvidenceUnavailableError("purge waits for the target workspace's worker")
    return fence


def open_tracked_purge_repository(
    workspace: LocalWorkspace, *, expected_cache_identity: tuple[int, int], directory_fd: int
) -> ForgeJobRepository:
    """Require the orphan's existing, schema-validated receipt inventory before admission."""
    try:
        return ForgeJobRepository(
            workspace.cache_dir / "forge-jobs.sqlite3",
            create=False,
            workspace_id=workspace.workspace_id,
            expected_directory_identity=expected_cache_identity,
            bound_directory_fd=directory_fd,
        )
    except ForgeJobStorageError as error:
        try:
            metadata = os.fstat(directory_fd)
        except OSError:
            metadata = None
        if metadata is None or (metadata.st_dev, metadata.st_ino) != expected_cache_identity:
            raise LocalEvidenceInvalidArgumentError("purge target cache was replaced") from error
        raise LocalEvidenceInvalidArgumentError("purge target is untracked") from error


__all__ = ["acquire_purge_worker_fence", "open_tracked_purge_repository"]
