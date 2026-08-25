"""Same-common-directory worktree reconciliation for local workspace evidence."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from contextunity.core.exceptions import ConfigurationError

from . import workspace_git as _workspace_git
from . import workspace_manifest as _workspace_manifest
from .worktree_contracts import CommonDirectoryIdentity, LocalWorkspace, WorkspaceManifest

type WorkspaceIdentity = Callable[[Path], tuple[CommonDirectoryIdentity, str, str]]

_MAX_PURGE_TOMBSTONES = 1


@dataclass(frozen=True)
class DiscoveredWorkspace:
    """One bounded same-common-dir worktree record without exposing cache paths."""

    workspace_id: str
    root: Path
    common_dir: Path
    instance_token: str
    state: Literal["active", "uninitialized", "orphaned"]
    cache_dir: Path | None


def listed_worktree_roots(
    current: LocalWorkspace,
    *,
    workspace_is_current: Callable[[LocalWorkspace], bool],
    git_runner: Callable[..., bytes],
) -> tuple[Path, ...]:
    """Return one authoritative, bounded worktree-list snapshot for the current common dir."""
    if not workspace_is_current(current):
        raise ConfigurationError("Configured ContextUnity worktree was replaced")
    roots = _workspace_git.parse_worktree_porcelain(
        git_runner(
            current.common_dir or current.root,
            "worktree",
            "list",
            "--porcelain",
            "-z",
            max_output_bytes=_workspace_git.MAX_WORKTREE_PORCELAIN_BYTES,
            timeout_seconds=5,
        )
    )
    if current.root not in roots:
        raise ConfigurationError("Git worktree discovery omitted the configured worktree")
    return roots


def _is_purge_tombstone(name: str) -> bool:
    parts = name.split(".")
    return (
        len(parts) == 4
        and parts[0] == ""
        and parts[3] == "purging"
        and len(parts[1]) == 24
        and len(parts[2]) == 24
        and all(character in "0123456789abcdef" for character in parts[1])
        and all(character in "0123456789abcdef" for character in parts[2])
    )


def discover_workspaces(
    current: LocalWorkspace,
    *,
    cache_root: Path,
    workspace_is_current: Callable[[LocalWorkspace], bool],
    workspace_identity: WorkspaceIdentity,
    git_runner: Callable[..., bytes],
) -> tuple[DiscoveredWorkspace, ...]:
    """Discover only sibling worktrees with manifests beneath the configured cache root."""
    roots = listed_worktree_roots(
        current,
        workspace_is_current=workspace_is_current,
        git_runner=git_runner,
    )
    identities: dict[Path, tuple[CommonDirectoryIdentity, str, str]] = {}
    for root in roots:
        git_root = Path(git_runner(root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
        if git_root != root:
            raise ConfigurationError("Git worktree discovery returned a non-canonical root")
        common_dir_identity, legacy_id, instance_token = workspace_identity(root)
        if common_dir_identity != current.common_dir_identity:
            raise ConfigurationError("Git worktree discovery crossed a foreign common directory")
        identities[root] = (common_dir_identity, legacy_id, instance_token)

    manifests_by_root: dict[Path, tuple[WorkspaceManifest, Path]] = {}
    cache_parent = _workspace_manifest.cache_parent(cache_root)
    parent_descriptor = _workspace_manifest.open_directory(cache_parent)
    try:
        workspace_entries = 0
        tombstone_entries = 0
        with os.scandir(parent_descriptor) as entries:
            for entry in entries:
                tombstone = _is_purge_tombstone(entry.name)
                if tombstone:
                    tombstone_entries += 1
                    if tombstone_entries > _MAX_PURGE_TOMBSTONES:
                        raise ConfigurationError(
                            "Forge workspace discovery exceeds its purge tombstone bound"
                        )
                else:
                    workspace_entries += 1
                    if workspace_entries > _workspace_git.MAX_DISCOVERED_WORKTREES:
                        raise ConfigurationError(
                            "Forge workspace discovery exceeds its workspace item bound"
                        )
                try:
                    descriptor = os.open(
                        entry.name,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
                        dir_fd=parent_descriptor,
                    )
                except OSError as error:
                    raise ConfigurationError(
                        "Forge workspace cache contains an unsafe entry"
                    ) from error
                try:
                    metadata = _workspace_manifest.validate_cache_directory(descriptor)
                    if tombstone:
                        if stat.S_IMODE(metadata.st_mode) != 0o700:
                            raise ConfigurationError("Forge workspace purge tombstone is unsafe")
                        continue
                    name = entry.name
                    if len(name) != 24 or not all(
                        character in "0123456789abcdef" for character in name
                    ):
                        raise ConfigurationError("Forge workspace cache identity is invalid")
                    try:
                        os.stat(
                            _workspace_manifest.WORKSPACE_MANIFEST_NAME,
                            dir_fd=descriptor,
                            follow_symlinks=False,
                        )
                    except FileNotFoundError:
                        continue
                    manifest = _workspace_manifest.read_workspace_manifest_from_descriptor(
                        descriptor, name
                    )
                    current_metadata = os.stat(
                        entry.name, dir_fd=parent_descriptor, follow_symlinks=False
                    )
                    if (current_metadata.st_dev, current_metadata.st_ino) != (
                        metadata.st_dev,
                        metadata.st_ino,
                    ):
                        raise ConfigurationError(
                            "Forge workspace cache directory was replaced during manifest read"
                        )
                    cache_dir = cache_parent / name
                    if manifest.workspace_id != name or manifest.root in manifests_by_root:
                        raise ConfigurationError("Forge workspace manifest identity is ambiguous")
                    if manifest.common_dir_identity != current.common_dir_identity:
                        raise ConfigurationError(
                            "Forge workspace manifest belongs to a foreign repository"
                        )
                    manifests_by_root[manifest.root] = (manifest, cache_dir)
                finally:
                    os.close(descriptor)
    finally:
        os.close(parent_descriptor)

    records: list[DiscoveredWorkspace] = []
    for root in roots:
        common_dir_identity, legacy_id, instance_token = identities[root]
        if known := manifests_by_root.pop(root, None):
            manifest, cache_dir = known
            if manifest.instance_token != instance_token:
                raise ConfigurationError("Forge workspace manifest identity was replaced")
            records.append(
                DiscoveredWorkspace(
                    workspace_id=manifest.workspace_id,
                    root=root,
                    common_dir=common_dir_identity.path,
                    instance_token=instance_token,
                    state="active",
                    cache_dir=cache_dir,
                )
            )
        else:
            records.append(
                DiscoveredWorkspace(
                    workspace_id=legacy_id,
                    root=root,
                    common_dir=common_dir_identity.path,
                    instance_token=instance_token,
                    state="uninitialized",
                    cache_dir=None,
                )
            )
    for manifest, cache_dir in manifests_by_root.values():
        records.append(
            DiscoveredWorkspace(
                workspace_id=manifest.workspace_id,
                root=manifest.root,
                common_dir=manifest.common_dir,
                instance_token=manifest.instance_token,
                state="orphaned",
                cache_dir=cache_dir,
            )
        )
    if len(records) > _workspace_git.MAX_DISCOVERED_WORKTREES:
        raise ConfigurationError("Forge workspace discovery exceeds its item bound")
    return tuple(sorted(records, key=lambda item: (item.root.as_posix(), item.workspace_id)))
