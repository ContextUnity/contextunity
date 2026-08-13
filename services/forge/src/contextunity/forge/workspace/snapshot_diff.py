"""Public façade for read-only persisted Code Map snapshot comparison."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable

from contextunity.forge.workspace.contracts import WorktreeDiffResponse
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import LocalWorkspace, workspace_instance_is_current
from contextunity.forge.workspace.snapshot_compare import compare_snapshot_contents, read_snapshot
from contextunity.forge.workspace.snapshot_reader import (
    DATABASE_NAME,
    MAX_FILES,
    Snapshot,
    identity,
    manifest_binding_matches,
    unavailable,
)

_MAX_FILES = MAX_FILES


def _ensure_snapshot_current(snapshot: Snapshot, require_current: bool) -> None:
    if require_current and not workspace_instance_is_current(snapshot.workspace):
        raise unavailable("Active Code Map snapshot workspace was replaced")
    directory = -1
    try:
        directory = os.open(
            snapshot.workspace.cache_dir,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
        if (
            identity(os.fstat(directory)) != snapshot.cache_identity
            or not manifest_binding_matches(directory, snapshot.manifest)
            or not _database_identity_matches_snapshot(directory, snapshot.database_identity)
        ):
            raise unavailable("Code Map snapshot storage identity changed")
    except OSError as error:
        raise unavailable("Code Map snapshot cache is unavailable", error) from error
    finally:
        if directory >= 0:
            os.close(directory)


def _database_identity_matches_snapshot(directory: int, expected: tuple[int, int]) -> bool:
    try:
        metadata = os.stat(DATABASE_NAME, dir_fd=directory, follow_symlinks=False)
    except OSError:
        return False
    return (
        stat.S_ISREG(metadata.st_mode)
        and metadata.st_uid == os.getuid()
        and identity(metadata) == expected
    )


def snapshot_store(
    workspace: LocalWorkspace,
    *,
    require_current: bool = False,
    check: Callable[[], None] | None = None,
    projection: Callable[[], None] | None = None,
) -> tuple[bool, str | None, str | None]:
    """Return validated persisted snapshot metadata for safe list projections."""
    try:
        snapshot = read_snapshot(workspace, require_current=require_current, check=check)
    except LocalEvidenceUnavailableError as error:
        if isinstance(error.__cause__, FileNotFoundError):
            return False, None, None
        raise
    _ensure_snapshot_current(snapshot, require_current)
    if projection is not None:
        projection()
    _ensure_snapshot_current(snapshot, require_current)
    return True, snapshot.fingerprint.corpus_hash, snapshot.fingerprint.index_version


def compare_snapshots(
    base_workspace: LocalWorkspace,
    other_workspace: LocalWorkspace,
    *,
    limit: int,
    base_require_current: bool = False,
    other_require_current: bool = False,
    check: Callable[[], None] | None = None,
) -> WorktreeDiffResponse:
    """Compare two complete persisted snapshots without Git, refresh, or source reads."""
    base = read_snapshot(base_workspace, require_current=base_require_current, check=check)
    other = read_snapshot(other_workspace, require_current=other_require_current, check=check)
    _ensure_snapshot_current(base, base_require_current)
    _ensure_snapshot_current(other, other_require_current)
    response = compare_snapshot_contents(base, other, limit=limit, check=check)
    _ensure_snapshot_current(base, base_require_current)
    _ensure_snapshot_current(other, other_require_current)
    return response


__all__ = ["compare_snapshots", "snapshot_store"]
