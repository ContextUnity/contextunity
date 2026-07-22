"""Trusted local-worktree resolution for Forge stdio evidence tools."""

from __future__ import annotations

import hashlib
import os
import selectors
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from contextunity.core.config import get_env
from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.config import ForgeConfig
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)

_GIT_TIMEOUT_SECONDS = 10
_DEFAULT_GIT_OUTPUT_BYTES = 4 * 1024 * 1024
_READ_CHUNK_BYTES = 64 * 1024


class GitOutputLimitError(RuntimeError):
    """Internal marker for a Git stream that exceeded its in-process byte budget."""


_ALLOWED_AST_ROOTS = frozenset({"packages", "services", "extensions"})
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


@dataclass(frozen=True)
class LocalWorkspace:
    """One launcher-owned, canonical ContextUnity worktree."""

    root: Path
    workspace_root: Path
    cache_dir: Path
    workspace_id: str
    common_dir: Path | None = None
    instance_token: str = ""


def _git_environment() -> dict[str, str]:
    """Return a non-interactive, minimal environment for fixed Git commands."""
    return {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_PAGER": "cat",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
        "PAGER": "cat",
        "PATH": get_env("PATH") or "",
    }


def _read_bounded_process(
    process: subprocess.Popen[bytes], *, max_output_bytes: int, timeout_seconds: float
) -> bytes:
    selector = selectors.DefaultSelector()
    streams = [stream for stream in (process.stdout, process.stderr) if stream is not None]
    for stream in streams:
        selector.register(stream, selectors.EVENT_READ)
    stdout = bytearray()
    consumed = 0
    deadline = time.monotonic() + timeout_seconds
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, timeout_seconds)
            events = selector.select(remaining)
            if not events:
                if process.poll() is None:
                    raise subprocess.TimeoutExpired(process.args, timeout_seconds)
                continue
            for key, _mask in events:
                chunk = os.read(key.fd, _READ_CHUNK_BYTES)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                consumed += len(chunk)
                if consumed > max_output_bytes:
                    raise GitOutputLimitError("Git output exceeds its byte bound")
                if key.fileobj is process.stdout:
                    stdout.extend(chunk)
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        selector.close()
    return_code = process.wait()
    if return_code != 0:
        raise subprocess.CalledProcessError(return_code, process.args)
    return bytes(stdout)


def run_git(
    root: Path,
    *args: str,
    max_output_bytes: int = _DEFAULT_GIT_OUTPUT_BYTES,
    timeout_seconds: float = _GIT_TIMEOUT_SECONDS,
) -> bytes:
    """Run a fixed read-only Git subcommand with config, time, and byte isolation."""
    if max_output_bytes < 0:
        raise LocalEvidenceUnavailableError("Git output budget is invalid")
    command = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
        "-c",
        f"core.hooksPath={os.devnull}",
        "-C",
        str(root),
        *args,
    ]
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_git_environment(),
        )
        return _read_bounded_process(
            process,
            max_output_bytes=max_output_bytes,
            timeout_seconds=timeout_seconds,
        )
    except (
        FileNotFoundError,
        GitOutputLimitError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
    ) as error:
        raise LocalEvidenceUnavailableError(
            "Local evidence requires a bounded readable canonical Git worktree"
        ) from error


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


def _secure_cache_directory(base_cache: Path, workspace_id: str) -> Path:
    """Create an owner-only cache path without following caller-visible symlinks."""
    absolute_base = base_cache.expanduser().absolute()
    current = Path(absolute_base.anchor)
    for part in absolute_base.parts[1:]:
        current /= part
        if current.is_symlink():
            raise ConfigurationError("Configured Forge cache path must not traverse symlinks")
    absolute_base.mkdir(parents=True, exist_ok=True)
    cache_dir = absolute_base / "contextunity" / "workspaces" / workspace_id
    current = absolute_base
    for part in ("contextunity", "workspaces", workspace_id):
        current /= part
        if current.is_symlink():
            raise ConfigurationError("Forge workspace cache must not use symlinks")
        current.mkdir(exist_ok=True)
    resolved_base = absolute_base.resolve()
    resolved_cache = cache_dir.resolve()
    try:
        resolved_cache.relative_to(resolved_base)
    except ValueError as error:
        raise ConfigurationError("Forge workspace cache escapes its configured root") from error
    for owned in (absolute_base, absolute_base / "contextunity", cache_dir.parent, cache_dir):
        if owned.stat().st_uid != os.getuid():
            raise ConfigurationError("Forge workspace cache has an unexpected owner")
        owned.chmod(0o700)
    return resolved_cache


def _marker_matches_or_create(cache_dir: Path, encoded: bytes) -> bool:
    marker = cache_dir / ".workspace-instance"
    try:
        descriptor = os.open(
            marker,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600,
        )
    except FileExistsError:
        try:
            descriptor = os.open(marker, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        except OSError as error:
            raise ConfigurationError("Forge workspace identity marker is unsafe") from error
        try:
            persisted = os.read(descriptor, 256)
            if os.read(descriptor, 1):
                raise ConfigurationError("Forge workspace identity marker is oversized")
        finally:
            os.close(descriptor)
        return persisted == encoded
    except OSError as error:
        raise ConfigurationError("Unable to bind workspace identity") from error
    try:
        written = 0
        while written < len(encoded):
            count = os.write(descriptor, encoded[written:])
            if count <= 0:
                raise ConfigurationError("Forge workspace identity marker write was incomplete")
            written += count
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return True


def _bind_workspace_instance(
    cache_root: Path,
    *,
    legacy_workspace_id: str,
    instance_token: str,
) -> tuple[str, Path]:
    """Preserve the legacy namespace once, then fork it on repository replacement."""
    encoded = instance_token.encode()
    legacy_cache = _secure_cache_directory(cache_root, legacy_workspace_id)
    if _marker_matches_or_create(legacy_cache, encoded):
        return legacy_workspace_id, legacy_cache
    replacement_id = hashlib.sha256(
        f"{legacy_workspace_id}\0{instance_token}".encode()
    ).hexdigest()[:24]
    replacement_cache = _secure_cache_directory(cache_root, replacement_id)
    if not _marker_matches_or_create(replacement_cache, encoded):
        raise ConfigurationError("Forge replacement workspace identity collided")
    return replacement_id, replacement_cache


def resolve_workspace(config: ForgeConfig, *, cache_root: Path | None = None) -> LocalWorkspace:
    """Resolve and verify the one worktree allowed to local stdio tools."""
    configured_root = _configured_path(config, "monorepo_path").resolve()
    if not configured_root.is_dir():
        raise ConfigurationError("Configured ContextUnity monorepo root is unavailable")

    git_root = Path(
        run_git(configured_root, "rev-parse", "--show-toplevel").decode().strip()
    ).resolve()
    if git_root != configured_root:
        raise ConfigurationError("Configured monorepo root does not match its Git worktree")

    common_dir_raw = run_git(git_root, "rev-parse", "--git-common-dir").decode().strip()
    common_dir = (
        (git_root / common_dir_raw).resolve()
        if not Path(common_dir_raw).is_absolute()
        else Path(common_dir_raw).resolve()
    )
    root_stat = git_root.stat()
    common_stat = common_dir.stat()
    legacy_workspace_id = hashlib.sha256(f"{git_root}\0{common_dir}".encode()).hexdigest()[:24]
    instance_token = (
        f"{root_stat.st_dev}:{root_stat.st_ino}\0{common_stat.st_dev}:{common_stat.st_ino}"
    )

    configured_workspace = _configured_path(config, "workspace_path").resolve()
    try:
        git_root.relative_to(configured_workspace)
    except ValueError as error:
        raise ConfigurationError(
            "Configured Forge workspace does not contain the Git worktree"
        ) from error

    workspace_id, cache_dir = _bind_workspace_instance(
        cache_root or default_cache_root(),
        legacy_workspace_id=legacy_workspace_id,
        instance_token=instance_token,
    )
    return LocalWorkspace(
        root=git_root,
        workspace_root=configured_workspace,
        cache_dir=cache_dir,
        workspace_id=workspace_id,
        common_dir=common_dir,
        instance_token=instance_token,
    )


def workspace_instance_is_current(workspace: LocalWorkspace) -> bool:
    """Return false once the bound repository/worktree has been replaced."""
    if workspace.common_dir is None or not workspace.instance_token:
        return True
    try:
        root_stat = workspace.root.stat()
        common_stat = workspace.common_dir.stat()
    except OSError:
        return False
    current = f"{root_stat.st_dev}:{root_stat.st_ino}\0{common_stat.st_dev}:{common_stat.st_ino}"
    return current == workspace.instance_token


@contextmanager
def workspace_lock(workspace: LocalWorkspace) -> Generator[None]:
    """Serialize publication of workspace-derived cache artifacts."""
    import fcntl

    lock_path = workspace.cache_dir / "workspace-cache.lock"
    lock_path.touch(mode=0o600, exist_ok=True)
    lock_path.chmod(0o600)
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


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
    if parts[0] not in _ALLOWED_AST_ROOTS:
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


__all__ = [
    "GitOutputLimitError",
    "LocalWorkspace",
    "default_cache_root",
    "normalize_relative_path",
    "resolve_ast_path",
    "resolve_workspace",
    "run_git",
    "workspace_instance_is_current",
    "workspace_lock",
]
