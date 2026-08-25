"""Identity admission and revalidation for one orphan workspace purge target."""

from __future__ import annotations

import errno
import os
from collections.abc import Callable
from pathlib import Path

from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace

from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from .identity import DiscoveredWorkspace
from .workspace_manifest import workspace_from_manifest
from .worktree_contracts import LocalWorkspace


def admit_orphan_target(
    record: DiscoveredWorkspace, *, current: LocalWorkspace, cache_root: Path
) -> AdmittedOrphanWorkspace:
    """Bind an orphan record to its current cache-directory generation."""
    if record.state != "orphaned" or record.cache_dir is None:
        raise LocalEvidenceInvalidArgumentError("purge requires one orphaned workspace identity")
    target = workspace_from_manifest(cache_root, record.workspace_id)
    try:
        cache = target.cache_dir.stat()
    except OSError as error:
        raise LocalEvidenceInvalidArgumentError("purge target cache is unavailable") from error
    if (
        target.common_dir_identity is None
        or current.common_dir_identity is None
        or target.workspace_id == current.workspace_id
        or target.root != record.root
        or target.common_dir != record.common_dir
        or target.common_dir_identity != current.common_dir_identity
        or target.instance_token != record.instance_token
    ):
        raise LocalEvidenceInvalidArgumentError("purge requires one orphaned workspace identity")
    return {
        "workspace_id": target.workspace_id,
        "root": str(target.root),
        "common_dir": str(target.common_dir),
        "common_dir_device": target.common_dir_identity.device,
        "common_dir_inode": target.common_dir_identity.inode,
        "cache_dir": str(target.cache_dir),
        "cache_dir_device": cache.st_dev,
        "cache_dir_inode": cache.st_ino,
        "instance_token": target.instance_token,
    }


def _root_is_absent(path: str) -> bool:
    try:
        os.lstat(path)
    except OSError as error:
        if error.errno in {errno.ENOENT, errno.ENOTDIR}:
            return True
        raise LocalEvidenceUnavailableError("purge target root is unavailable") from error
    return False


def revalidate_orphan_target(
    target: AdmittedOrphanWorkspace,
    *,
    current: LocalWorkspace,
    records: Callable[[], tuple[DiscoveredWorkspace, ...]],
) -> None:
    """Reject source, repository, manifest, or cache-generation substitution."""
    if not _root_is_absent(target["root"]):
        raise LocalEvidenceInvalidArgumentError("purge target worktree still exists")
    try:
        cache = Path(target["cache_dir"]).stat()
    except OSError as error:
        raise LocalEvidenceInvalidArgumentError("purge target cache was replaced") from error
    if (cache.st_dev, cache.st_ino) != (
        target.get("cache_dir_device"),
        target.get("cache_dir_inode"),
    ):
        raise LocalEvidenceInvalidArgumentError("purge target cache was replaced")
    if current.common_dir_identity is None or (
        target["common_dir_device"],
        target["common_dir_inode"],
    ) != (current.common_dir_identity.device, current.common_dir_identity.inode):
        raise LocalEvidenceInvalidArgumentError("purge target repository generation was replaced")
    record = next((item for item in records() if item.workspace_id == target["workspace_id"]), None)
    if (
        record is None
        or record.state != "orphaned"
        or str(record.root) != target["root"]
        or str(record.common_dir) != target["common_dir"]
        or record.instance_token != target["instance_token"]
        or record.cache_dir is None
        or str(record.cache_dir) != target["cache_dir"]
    ):
        raise LocalEvidenceInvalidArgumentError("purge target is no longer an admitted orphan")


__all__ = ["admit_orphan_target", "revalidate_orphan_target"]
