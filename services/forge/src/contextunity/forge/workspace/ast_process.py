# pyright: reportPrivateUsage=false
"""Bounded ast-grep subprocess execution for snapshot-backed searches."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from contextunity.core.config import get_env

from .constants import _MAX_OUTPUT_BYTES
from .exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceQueryTimeoutError,
    LocalEvidenceUnavailableError,
)


def _subprocess_environment() -> dict[str, str]:
    """Return the minimal non-interactive environment for fixed local binaries."""
    return {"LC_ALL": "C", "PATH": get_env("PATH") or ""}


def _drain_stream(
    stream: BinaryIO,
    buffer: bytearray,
    overflow: list[bool],
    *,
    process: subprocess.Popen[bytes] | None = None,
    line_limit: int | None = None,
    stopped: list[bool] | None = None,
) -> None:
    """Drain one subprocess pipe while retaining only its bounded prefix."""
    total = 0
    while True:
        chunk = stream.read(8192)
        if not chunk:
            return
        total += len(chunk)
        if len(buffer) < _MAX_OUTPUT_BYTES:
            remaining = _MAX_OUTPUT_BYTES - len(buffer)
            buffer.extend(chunk[:remaining])
        if total > _MAX_OUTPUT_BYTES:
            overflow[0] = True
        if (
            process is not None
            and line_limit is not None
            and stopped is not None
            and buffer.count(b"\n") >= line_limit
        ):
            stopped[0] = True
            with suppress(OSError):
                process.terminate()
            return


def _run_ast_grep(
    command: list[str],
    *,
    cwd: Path,
    timeout_seconds: int,
    check: Callable[[], None] | None = None,
    stdout_line_limit: int | None = None,
    pass_fds: tuple[int, ...] = (),
) -> tuple[bytes, bytes]:
    """Run fixed-argv ast-grep with timeout and bounded output retention."""
    try:
        process = subprocess.Popen(
            command,
            cwd=str(cwd),
            env=_subprocess_environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=pass_fds,
        )
    except OSError as error:
        raise LocalEvidenceUnavailableError(
            "ast-grep is unavailable for local evidence search"
        ) from error
    assert process.stdout is not None
    assert process.stderr is not None
    from .code_map_query import register_workspace_subprocess, unregister_workspace_subprocess

    register_workspace_subprocess(process)
    stdout = bytearray()
    stderr = bytearray()
    stdout_overflow = [False]
    stderr_overflow = [False]
    stdout_stopped = [False]
    readers = [
        threading.Thread(
            target=_drain_stream,
            args=(process.stdout, stdout, stdout_overflow),
            kwargs={
                "process": process,
                "line_limit": stdout_line_limit,
                "stopped": stdout_stopped,
            },
        ),
        threading.Thread(target=_drain_stream, args=(process.stderr, stderr, stderr_overflow)),
    ]
    for reader in readers:
        reader.start()
    try:
        if check is None:
            exit_code = process.wait(timeout=timeout_seconds)
        else:
            timeout_at = time.monotonic() + timeout_seconds
            while True:
                check()
                try:
                    remaining = max(timeout_at - time.monotonic(), 0)
                    exit_code = process.wait(timeout=min(0.1, remaining))
                    check()
                    break
                except subprocess.TimeoutExpired as error:
                    if time.monotonic() >= timeout_at:
                        raise error
    except subprocess.TimeoutExpired as error:
        process.kill()
        _ = process.wait(timeout=5)
        raise LocalEvidenceUnavailableError(
            f"ast-grep timed out after {timeout_seconds}s"
        ) from error
    except LocalEvidenceQueryTimeoutError:
        process.kill()
        _ = process.wait(timeout=5)
        raise
    finally:
        for reader in readers:
            reader.join(timeout=5)
        try:
            for stream in (process.stdout, process.stderr):
                stream.close()
        finally:
            unregister_workspace_subprocess(process)
    if any(reader.is_alive() for reader in readers):
        raise LocalEvidenceInvariantError("ast-grep output stream did not close")
    if stdout_overflow[0] or stderr_overflow[0]:
        raise LocalEvidenceInvariantError("ast-grep output exceeded the local evidence limit")
    if exit_code == 1 and not stdout:
        return b"", b""
    if exit_code != 0 and not stdout_stopped[0]:
        # ast-grep reserves exit status 2 for invalid CLI or pattern input.
        # Forge fixes every other argument before spawning, leaving the user pattern.
        if exit_code == 2:
            raise LocalEvidenceInvalidArgumentError("ast-grep rejected the structural pattern")
        raise LocalEvidenceUnavailableError("ast-grep search failed")
    return bytes(stdout), bytes(stderr)


__all__ = ["_run_ast_grep"]
