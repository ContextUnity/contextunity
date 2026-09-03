"""Bounded fixed-argv Git operations for local workspace evidence."""

from __future__ import annotations

import os
import selectors
import subprocess
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from contextunity.core.config import get_env
from contextunity.core.exceptions import ConfigurationError

from .exceptions import LocalEvidenceUnavailableError

_GIT_TIMEOUT_SECONDS = 10
_DEFAULT_GIT_OUTPUT_BYTES = 4 * 1024 * 1024
_READ_CHUNK_BYTES = 64 * 1024
MAX_WORKTREE_PORCELAIN_BYTES = 1024 * 1024
MAX_DISCOVERED_WORKTREES = 128


class GitOutputLimitError(RuntimeError):
    """Internal marker for a Git stream that exceeded its in-process byte budget."""


type ProcessTracker = Callable[[object], None]
type ProcessTrackingProvider = Callable[[], tuple[ProcessTracker, ProcessTracker]]


def _ignore_process(_process: object) -> None:
    return None


def _default_process_tracking() -> tuple[ProcessTracker, ProcessTracker]:
    return _ignore_process, _ignore_process


_process_tracking: ProcessTrackingProvider = _default_process_tracking


def configure_process_tracking(*, provider: ProcessTrackingProvider) -> None:
    """Inject the request owner that tracks Git children for cancellation."""
    global _process_tracking
    _process_tracking = provider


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
    process: subprocess.Popen[bytes],
    *,
    max_output_bytes: int,
    timeout_seconds: float,
    check: Callable[[], None] | None = None,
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
            if check is not None:
                check()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, timeout_seconds)
            events = selector.select(remaining)
            if not events:
                if process.poll() is None:
                    raise subprocess.TimeoutExpired(process.args, timeout_seconds)
                continue
            for key, _mask in events:
                if check is not None:
                    check()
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
        try:
            with suppress(ProcessLookupError):
                process.kill()
        finally:
            process.wait()
        raise
    finally:
        selector.close()
        for stream in streams:
            with suppress(OSError):
                stream.close()
    return_code = process.wait()
    if return_code != 0:
        raise subprocess.CalledProcessError(return_code, process.args)
    return bytes(stdout)


def run_git(
    root: Path,
    *args: str,
    max_output_bytes: int = _DEFAULT_GIT_OUTPUT_BYTES,
    timeout_seconds: float = _GIT_TIMEOUT_SECONDS,
    check: Callable[[], None] | None = None,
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
        register_workspace_subprocess, unregister_workspace_subprocess = _process_tracking()
        try:
            register_workspace_subprocess(process)
        except BaseException:
            try:
                with suppress(ProcessLookupError):
                    process.kill()
            finally:
                process.wait()
            raise
        try:
            return _read_bounded_process(
                process,
                max_output_bytes=max_output_bytes,
                timeout_seconds=timeout_seconds,
                check=check,
            )
        finally:
            unregister_workspace_subprocess(process)
    except (
        GitOutputLimitError,
        OSError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
    ) as error:
        raise LocalEvidenceUnavailableError(
            "Local evidence requires a bounded readable canonical Git worktree"
        ) from error


def parse_worktree_porcelain(encoded: bytes) -> tuple[Path, ...]:
    """Parse only the fixed Git porcelain records needed for bounded worktree discovery."""
    if len(encoded) > MAX_WORKTREE_PORCELAIN_BYTES:
        raise ConfigurationError("Git worktree discovery exceeds its byte bound")
    records = encoded.split(b"\0\0")
    roots: list[Path] = []
    seen_roots: set[Path] = set()
    bare_seen = False
    nonempty_record_count = 0
    for record in records:
        if not record:
            continue
        is_first_record = nonempty_record_count == 0
        nonempty_record_count += 1
        if nonempty_record_count > MAX_DISCOVERED_WORKTREES:
            raise ConfigurationError("Git worktree discovery exceeds its item bound")
        fields = record.split(b"\0")
        if not fields or not fields[0].startswith(b"worktree "):
            raise ConfigurationError("Git worktree porcelain is malformed")
        seen_fields: set[bytes] = set()
        for field in fields:
            key, separator, value = field.partition(b" ")
            if key in seen_fields or key not in {
                b"worktree",
                b"HEAD",
                b"branch",
                b"detached",
                b"locked",
                b"prunable",
                b"bare",
            }:
                raise ConfigurationError("Git worktree porcelain is malformed")
            if key in {b"worktree", b"HEAD", b"branch", b"locked", b"prunable"} and (
                not separator or not value
            ):
                raise ConfigurationError("Git worktree porcelain is malformed")
            if key in {b"detached", b"bare"} and separator:
                raise ConfigurationError("Git worktree porcelain is malformed")
            seen_fields.add(key)
        is_bare = b"bare" in seen_fields
        is_prunable = b"prunable" in seen_fields
        if is_bare:
            if bare_seen or not is_first_record or seen_fields != {b"worktree", b"bare"}:
                raise ConfigurationError("Git worktree porcelain is malformed")
            bare_seen = True
        elif b"HEAD" not in seen_fields:
            raise ConfigurationError("Git worktree porcelain is malformed")
        try:
            raw_root = fields[0][len(b"worktree ") :].decode("utf-8")
        except UnicodeDecodeError as error:
            raise ConfigurationError("Git worktree path is not UTF-8") from error
        path = Path(raw_root)
        if not raw_root or not path.is_absolute():
            raise ConfigurationError("Git worktree path is not canonical")
        if is_prunable:
            continue
        try:
            root = path.resolve(strict=True)
        except OSError as error:
            raise ConfigurationError("Git worktree path is unavailable") from error
        if str(root) != raw_root or root in seen_roots:
            raise ConfigurationError("Git worktree identity is ambiguous")
        seen_roots.add(root)
        if len(seen_roots) > MAX_DISCOVERED_WORKTREES:
            raise ConfigurationError("Git worktree discovery exceeds its item bound")
        if is_bare:
            continue
        roots.append(root)
    return tuple(roots)
