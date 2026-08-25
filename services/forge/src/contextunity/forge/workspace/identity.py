"""Trusted local-worktree resolution and locks for Forge stdio evidence tools."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from contextunity.core.config import get_env
from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.config import ForgeConfig
from contextunity.forge.workspace.constants import AST_SOURCE_ROOTS
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError

from . import workspace_git as _workspace_git
from . import worktree_discovery as _worktree_discovery
from .worktree_contracts import CommonDirectoryIdentity, LocalWorkspace, WorkspaceManifest

from .workspace_manifest import (  # isort: skip
    WORKSPACE_MANIFEST_NAME as _WORKSPACE_MANIFEST_NAME,
    cache_parent as _cache_parent,
    marker_matches_or_create as _marker_matches_or_create,
    open_directory as _open_directory,
    read_workspace_manifest_from_directory as _read_workspace_manifest,
    workspace_cache_directory,
    write_workspace_manifest as _write_workspace_manifest,
    read_workspace_manifest,
    workspace_from_manifest,
    workspace_manifest,
)

GitOutputLimitError = _workspace_git.GitOutputLimitError


def run_git(
    root: Path,
    *args: str,
    max_output_bytes: int = 4 * 1024 * 1024,
    timeout_seconds: float = 10,
    check: Callable[[], None] | None = None,
) -> bytes:
    return _workspace_git.run_git(
        root,
        *args,
        max_output_bytes=max_output_bytes,
        timeout_seconds=timeout_seconds,
        check=check,
    )


_BLOCKED_PATH_PARTS = frozenset(
    {
        ".contextunity",
        ".git",
        ".venv",
        "__pycache__",
        "node_modules",
        ".ssh",
        "secret",
        "secrets",
    }
)


def default_cache_root() -> Path:
    """Return the XDG cache parent for disposable local evidence databases."""
    xdg_cache = (get_env("XDG_CACHE_HOME") or "").strip()
    return Path(xdg_cache) if xdg_cache else Path.home() / ".cache"


def _configured_path(config: ForgeConfig, name: str) -> Path:
    """Read a ForgeConfig path property while retaining test-friendly call support."""
    raw = getattr(config, name)
    value = raw() if callable(raw) else raw
    if not isinstance(value, Path):
        raise ConfigurationError(f"Forge configuration {name} did not resolve to a path")
    return value


def _canonical_directory(path: Path, *, label: str) -> Path:
    """Require one existing absolute directory with no symlink alias."""
    absolute = path.expanduser().absolute()
    try:
        canonical = absolute.resolve(strict=True)
    except OSError as error:
        raise ConfigurationError(f"Configured {label} is unavailable") from error
    if not canonical.is_dir():
        raise ConfigurationError(f"Configured {label} is unavailable")
    if not path.is_absolute() or path != canonical:
        raise ConfigurationError(f"Configured {label} must be canonical and must not use symlinks")
    return canonical


def common_directory_identity(path: Path) -> CommonDirectoryIdentity:
    """Capture a canonical Git common-directory generation without following its leaf."""
    canonical = _canonical_directory(path, label="Git common directory")
    try:
        descriptor = os.open(
            canonical,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
        )
    except OSError as error:
        raise ConfigurationError("Git common directory is unavailable") from error
    try:
        metadata = os.fstat(descriptor)
        current = os.stat(canonical, follow_symlinks=False)
        if not stat.S_ISDIR(metadata.st_mode) or (current.st_dev, current.st_ino) != (
            metadata.st_dev,
            metadata.st_ino,
        ):
            raise ConfigurationError("Git common directory was replaced during identity capture")
        return CommonDirectoryIdentity(
            path=canonical,
            device=metadata.st_dev,
            inode=metadata.st_ino,
        )
    except OSError as error:
        raise ConfigurationError("Git common directory is unavailable") from error
    finally:
        os.close(descriptor)


def _bind_workspace_instance(
    cache_root: Path,
    *,
    legacy_workspace_id: str,
    instance_token: str,
) -> tuple[str, Path]:
    """Preserve the legacy namespace once, then fork it on repository replacement."""
    encoded = instance_token.encode()
    legacy_cache = workspace_cache_directory(cache_root, legacy_workspace_id)
    if _marker_matches_or_create(legacy_cache, encoded):
        return legacy_workspace_id, legacy_cache
    replacement_id = hashlib.sha256(
        f"{legacy_workspace_id}\0{instance_token}".encode()
    ).hexdigest()[:24]
    replacement_cache = workspace_cache_directory(cache_root, replacement_id)
    if not _marker_matches_or_create(replacement_cache, encoded):
        raise ConfigurationError("Forge replacement workspace identity collided")
    return replacement_id, replacement_cache


workspace_cache_parent = _cache_parent


read_workspace_manifest_path = _read_workspace_manifest


def _workspace_identity(git_root: Path) -> tuple[CommonDirectoryIdentity, str, str]:
    common_dir_raw = run_git(git_root, "rev-parse", "--git-common-dir").decode().strip()
    common_dir_path = Path(common_dir_raw)
    common_dir = _canonical_directory(
        git_root / common_dir_path if not common_dir_path.is_absolute() else common_dir_path,
        label="Git common directory",
    )
    common_dir_identity = common_directory_identity(common_dir)
    root_stat = git_root.stat()
    legacy_workspace_id = hashlib.sha256(f"{git_root}\0{common_dir}".encode()).hexdigest()[:24]
    instance_token = (
        f"{root_stat.st_dev}:{root_stat.st_ino}\0"
        f"{common_dir_identity.device}:{common_dir_identity.inode}"
    )
    return common_dir_identity, legacy_workspace_id, instance_token


def _ensure_workspace_manifest(workspace: LocalWorkspace) -> None:
    if not workspace_instance_is_current(workspace):
        raise ConfigurationError("Configured ContextUnity worktree was replaced")
    manifest_path = workspace.cache_dir / _WORKSPACE_MANIFEST_NAME
    if manifest_path.exists() or manifest_path.is_symlink():
        workspace_manifest(workspace)
        return
    _write_workspace_manifest(workspace)


def resolve_workspace_root(
    root: Path,
    *,
    cache_root: Path,
    expected_common_dir_identity: CommonDirectoryIdentity | None = None,
) -> LocalWorkspace:
    """Bind an exact existing Git worktree to its owner-only local cache directory."""
    candidate = _canonical_directory(root, label="ContextUnity worktree root")
    git_root = Path(run_git(candidate, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    if git_root != candidate:
        raise ConfigurationError("Configured worktree root does not match its Git worktree")
    common_dir_identity, legacy_workspace_id, instance_token = _workspace_identity(git_root)
    if (
        expected_common_dir_identity is not None
        and common_dir_identity != expected_common_dir_identity
    ):
        raise ConfigurationError(
            "Git common directory identity does not match the expected generation"
        )
    workspace_id, cache_dir = _bind_workspace_instance(
        cache_root,
        legacy_workspace_id=legacy_workspace_id,
        instance_token=instance_token,
    )
    workspace = LocalWorkspace(
        root=git_root,
        workspace_root=git_root.parent,
        cache_dir=cache_dir,
        workspace_id=workspace_id,
        common_dir=common_dir_identity.path,
        common_dir_identity=common_dir_identity,
        instance_token=instance_token,
    )
    _ensure_workspace_manifest(workspace)
    return workspace


def resolve_workspace(
    config: ForgeConfig,
    *,
    cache_root: Path | None = None,
    expected_common_dir_identity: CommonDirectoryIdentity | None = None,
) -> LocalWorkspace:
    """Resolve and verify the one worktree allowed to local stdio tools."""
    configured_root = _canonical_directory(
        _configured_path(config, "monorepo_path"), label="ContextUnity monorepo root"
    )
    git_root = Path(
        run_git(configured_root, "rev-parse", "--show-toplevel").decode().strip()
    ).resolve()
    if git_root != configured_root:
        raise ConfigurationError("Configured monorepo root does not match its Git worktree")
    configured_workspace = _canonical_directory(
        _configured_path(config, "workspace_path"), label="Forge workspace root"
    )
    try:
        git_root.relative_to(configured_workspace)
    except ValueError as error:
        raise ConfigurationError(
            "Configured Forge workspace does not contain the Git worktree"
        ) from error
    workspace = resolve_workspace_root(
        git_root,
        cache_root=cache_root or default_cache_root(),
        expected_common_dir_identity=expected_common_dir_identity,
    )
    return LocalWorkspace(
        root=workspace.root,
        workspace_root=configured_workspace,
        cache_dir=workspace.cache_dir,
        workspace_id=workspace.workspace_id,
        common_dir=workspace.common_dir,
        common_dir_identity=workspace.common_dir_identity,
        instance_token=workspace.instance_token,
    )


def workspace_instance_is_current(workspace: LocalWorkspace) -> bool:
    """Return false once the bound repository/worktree has been replaced."""
    if (
        workspace.common_dir is None
        or workspace.common_dir_identity is None
        or not workspace.instance_token
    ):
        return True
    try:
        root_stat = workspace.root.stat()
        common_dir_identity = common_directory_identity(workspace.common_dir)
    except OSError:
        return False
    current = (
        f"{root_stat.st_dev}:{root_stat.st_ino}\0"
        f"{common_dir_identity.device}:{common_dir_identity.inode}"
    )
    return (
        current == workspace.instance_token and common_dir_identity == workspace.common_dir_identity
    )


@contextmanager
def workspace_lock(
    workspace: LocalWorkspace, *, directory_fd: int | None = None
) -> Generator[None]:
    """Serialize publication of workspace-derived cache artifacts."""
    import fcntl

    directory = (
        os.open(f"/proc/self/fd/{directory_fd}/.", os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY)
        if directory_fd is not None
        else _open_directory(workspace.cache_dir)
    )
    descriptor = -1
    locked = False
    try:
        descriptor = os.open(
            "workspace-cache.lock",
            os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
            dir_fd=directory,
        )
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_nlink != 1
            or metadata.st_mode & 0o077
        ):
            raise ConfigurationError("Forge workspace cache lock is unsafe")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        locked = True
        current = os.stat("workspace-cache.lock", dir_fd=directory, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise ConfigurationError("Forge workspace cache lock changed during acquisition")
        try:
            yield
        finally:
            if locked:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
    except OSError as error:
        raise ConfigurationError("Forge workspace cache lock is unsafe") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory)


def normalize_relative_path(raw: str, *, allow_secret_source_namespace: bool = False) -> str:
    """Validate a worktree-relative path under the caller's evidence policy."""
    path = PurePosixPath(raw)
    if not raw or "\x00" in raw or path.is_absolute() or ".." in path.parts:
        raise LocalEvidenceInvalidArgumentError("Path must be a non-empty workspace-relative path")
    allowed_blocked_parts: frozenset[str] = (
        frozenset({"secret", "secrets"}) if allow_secret_source_namespace else frozenset()
    )
    if any(
        part in _BLOCKED_PATH_PARTS and part not in allowed_blocked_parts for part in path.parts
    ):
        raise LocalEvidenceInvalidArgumentError("Path is outside the local evidence allowlist")
    if any(part.startswith(".env") for part in path.parts):
        raise LocalEvidenceInvalidArgumentError(
            "Secret-like paths are not available to local evidence tools"
        )
    return path.as_posix()


def resolve_ast_path(workspace: LocalWorkspace, raw: str) -> Path:
    """Resolve one allowlisted AST search path and reject escapes/special files."""
    relative = normalize_relative_path(raw, allow_secret_source_namespace=True)
    parts = PurePosixPath(relative).parts
    if parts[0] not in AST_SOURCE_ROOTS:
        raise LocalEvidenceInvalidArgumentError(
            "AST search paths must be below packages, services, or extensions"
        )
    unresolved = workspace.root
    for part in parts:
        unresolved /= part
        if unresolved.is_symlink():
            raise LocalEvidenceInvalidArgumentError("AST search paths must not traverse symlinks")
    candidate = unresolved.resolve()
    try:
        candidate.relative_to(workspace.root)
    except ValueError as error:
        raise LocalEvidenceInvalidArgumentError(
            "AST search path escapes the configured worktree"
        ) from error
    if not candidate.exists() or not (candidate.is_dir() or candidate.is_file()):
        raise LocalEvidenceInvalidArgumentError(
            "AST search path must be an existing regular file or directory"
        )
    return candidate


DiscoveredWorkspace = _worktree_discovery.DiscoveredWorkspace


def discover_workspaces(
    current: LocalWorkspace, *, cache_root: Path
) -> tuple[DiscoveredWorkspace, ...]:
    """Discover worktrees with callbacks scoped to this identity-resolution call."""
    return _worktree_discovery.discover_workspaces(
        current,
        cache_root=cache_root,
        workspace_is_current=workspace_instance_is_current,
        workspace_identity=_workspace_identity,
        git_runner=run_git,
    )


__all__ = [
    "CommonDirectoryIdentity",
    "DiscoveredWorkspace",
    "GitOutputLimitError",
    "LocalWorkspace",
    "WorkspaceManifest",
    "default_cache_root",
    "common_directory_identity",
    "discover_workspaces",
    "normalize_relative_path",
    "read_workspace_manifest",
    "resolve_ast_path",
    "resolve_workspace",
    "resolve_workspace_root",
    "run_git",
    "workspace_manifest",
    "workspace_instance_is_current",
    "workspace_lock",
    "workspace_from_manifest",
]
