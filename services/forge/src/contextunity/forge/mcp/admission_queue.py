"""Secure per-workspace FIFO tickets inside the MCP admission directory."""

from __future__ import annotations

import asyncio
import fcntl
import os
import re
import secrets
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Final

_DIRECTORY_FLAGS: Final = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
_FILE_FLAGS: Final = os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW
_WORKSPACE_ID = r"[0-9a-f]{24}"
_TICKET_PATTERN: Final = re.compile(
    rf"^workspace-(?P<workspace_id>{_WORKSPACE_ID})\.ticket-(?P<sequence>[0-9]{{20}})-"
    r"(?P<pid>[0-9]+)-(?P<start>[0-9]+)-(?P<token>[0-9a-f]{32})$"
)
_WORKSPACE_ID_PATTERN: Final = re.compile(rf"^{_WORKSPACE_ID}$")


def _workspace_name(workspace_id: str, suffix: str, state_error: Callable[[], Exception]) -> str:
    if _WORKSPACE_ID_PATTERN.fullmatch(workspace_id) is None:
        raise state_error()
    return f"workspace-{workspace_id}.{suffix}"


def open_admission_directory(runtime_dir: Path, state_error: Callable[[], Exception]) -> int:
    """Open or create one owner-only admission directory without following paths."""
    if not runtime_dir.is_absolute() or ".." in runtime_dir.parts:
        raise state_error()
    descriptor = os.open(Path(runtime_dir.anchor), _DIRECTORY_FLAGS)
    try:
        for component in runtime_dir.parts[1:]:
            try:
                child = os.open(component, _DIRECTORY_FLAGS, dir_fd=descriptor)
            except FileNotFoundError:
                try:
                    os.mkdir(component, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(component, _DIRECTORY_FLAGS, dir_fd=descriptor)
                metadata = os.fstat(child)
                if (
                    not stat.S_ISDIR(metadata.st_mode)
                    or metadata.st_uid != os.getuid()
                    or stat.S_IMODE(metadata.st_mode) != 0o700
                ):
                    os.close(child)
                    raise state_error()
            os.close(descriptor)
            descriptor = child
        metadata = os.fstat(descriptor)
        if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
            raise state_error()
        try:
            os.mkdir("mcp-admission", mode=0o700, dir_fd=descriptor)
        except FileExistsError:
            pass
        admission_fd = os.open("mcp-admission", _DIRECTORY_FLAGS, dir_fd=descriptor)
        metadata = os.fstat(admission_fd)
        if (
            not stat.S_ISDIR(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o700
        ):
            os.close(admission_fd)
            raise state_error()
        return admission_fd
    except OSError as error:
        raise state_error() from error
    finally:
        os.close(descriptor)


def acquire_slot(
    directory_fd: int, prefix: str, limit: int, state_error: Callable[[], Exception]
) -> int | None:
    """Acquire one bounded nonblocking capacity slot."""
    for index in range(limit):
        descriptor = _open_file(
            directory_fd, f"{prefix}-{index:02d}.lock", state_error, require_empty=False
        )
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(descriptor)
            continue
        except OSError as error:
            os.close(descriptor)
            raise state_error() from error
        return descriptor
    return None


def assert_capacity_profile(
    directory_fd: int,
    profile: bytes,
    state_error: Callable[[], Exception],
    profile_error: Callable[[], Exception],
) -> None:
    """Bind the shared slot namespace to one capacity profile."""
    descriptor = _open_file(directory_fd, "profile.lock", state_error, require_empty=False)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        os.lseek(descriptor, 0, os.SEEK_SET)
        existing = os.read(descriptor, 128)
        if not existing:
            os.write(descriptor, profile)
        elif existing != profile:
            raise profile_error()
    except OSError as error:
        raise state_error() from error
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _open_file(
    directory_fd: int,
    name: str,
    state_error: Callable[[], Exception],
    *,
    require_empty: bool = True,
) -> int:
    created = False
    try:
        try:
            descriptor = os.open(
                name, _FILE_FLAGS | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory_fd
            )
            created = True
        except FileExistsError:
            descriptor = os.open(name, _FILE_FLAGS, dir_fd=directory_fd)
        if created:
            os.fchmod(descriptor, 0o600)
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or require_empty
            and metadata.st_size != 0
        ):
            os.close(descriptor)
            raise state_error()
        return descriptor
    except OSError as error:
        raise state_error() from error


def _queue_lock(
    directory_fd: int, workspace_id: str, state_error: Callable[[], Exception]
) -> int | None:
    descriptor = _open_file(
        directory_fd, _workspace_name(workspace_id, "queue.lock", state_error), state_error
    )
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        return None
    except OSError as error:
        os.close(descriptor)
        raise state_error() from error
    return descriptor


def _release_lock(descriptor: int) -> None:
    try:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _ticket_entries(
    directory_fd: int, workspace_id: str, state_error: Callable[[], Exception]
) -> list[tuple[int, int, int, str]]:
    entries: list[tuple[int, int, int, str]] = []
    prefix = f"workspace-{workspace_id}.ticket-"
    try:
        names = os.listdir(directory_fd)
    except OSError as error:
        raise state_error() from error
    for name in names:
        if not name.startswith(prefix):
            continue
        match = _TICKET_PATTERN.fullmatch(name)
        if match is None or match["workspace_id"] != workspace_id:
            raise state_error()
        try:
            metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        except OSError as error:
            raise state_error() from error
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            raise state_error()
        entries.append((int(match["sequence"]), int(match["pid"]), int(match["start"]), name))
    return sorted(entries)


def _process_identity(pid: int, state_error: Callable[[], Exception]) -> tuple[bytes, int] | None:
    try:
        descriptor = os.open(f"/proc/{pid}/stat", os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise state_error() from error
    try:
        payload = os.read(descriptor, 4096)
    except OSError as error:
        raise state_error() from error
    finally:
        os.close(descriptor)
    _prefix, separator, fields = payload.rpartition(b") ")
    values = fields.split()
    if not separator or len(values) < 20 or not values[19].isdigit():
        raise state_error()
    return values[0], int(values[19])


def _current_owner(state_error: Callable[[], Exception]) -> tuple[int, int]:
    identity = _process_identity(os.getpid(), state_error)
    if identity is None:
        raise state_error()
    return os.getpid(), identity[1]


def _reap_dead_tickets(
    directory_fd: int, workspace_id: str, state_error: Callable[[], Exception]
) -> list[tuple[int, int, int, str]]:
    live: list[tuple[int, int, int, str]] = []
    for sequence, pid, start_time, name in _ticket_entries(directory_fd, workspace_id, state_error):
        identity = _process_identity(pid, state_error)
        if identity is not None and identity[0] != b"Z" and identity[1] == start_time:
            live.append((sequence, pid, start_time, name))
            continue
        try:
            os.unlink(name, dir_fd=directory_fd)
        except FileNotFoundError:
            continue
        except OSError as error:
            raise state_error() from error
    return live


def enqueue_workspace_ticket(
    directory_fd: int, workspace_id: str, state_error: Callable[[], Exception]
) -> str | None:
    """Create one empty owner ticket in this workspace FIFO order."""
    lock = _queue_lock(directory_fd, workspace_id, state_error)
    if lock is None:
        return None
    try:
        tickets = _reap_dead_tickets(directory_fd, workspace_id, state_error)
        sequence = max((ticket[0] for ticket in tickets), default=0) + 1
        if sequence >= 10**20:
            raise state_error()
        pid, start_time = _current_owner(state_error)
        name = _workspace_name(
            workspace_id,
            f"ticket-{sequence:020d}-{pid}-{start_time}-{secrets.token_hex(16)}",
            state_error,
        )
        descriptor = _open_file(directory_fd, name, state_error)
        os.close(descriptor)
        return name
    finally:
        _release_lock(lock)


def claim_workspace_execution(
    directory_fd: int,
    workspace_id: str,
    ticket_name: str,
    state_error: Callable[[], Exception],
) -> int | None:
    """Acquire the workspace execution lock only for the live FIFO head."""
    lock = _queue_lock(directory_fd, workspace_id, state_error)
    if lock is None:
        return None
    try:
        tickets = _reap_dead_tickets(directory_fd, workspace_id, state_error)
        if not tickets or tickets[0][3] != ticket_name:
            return None
        descriptor = _open_file(
            directory_fd, _workspace_name(workspace_id, "execute.lock", state_error), state_error
        )
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(descriptor)
            return None
        except OSError as error:
            os.close(descriptor)
            raise state_error() from error
        return descriptor
    finally:
        _release_lock(lock)


def complete_workspace_ticket(
    directory_fd: int,
    workspace_id: str,
    ticket_name: str,
    state_error: Callable[[], Exception],
) -> bool:
    """Remove the caller's ticket after it owns execution and all capacity slots."""
    lock = _queue_lock(directory_fd, workspace_id, state_error)
    if lock is None:
        return False
    try:
        tickets = _reap_dead_tickets(directory_fd, workspace_id, state_error)
        ticket = next((entry for entry in tickets if entry[3] == ticket_name), None)
        if ticket is None:
            return True
        if ticket[1:3] != _current_owner(state_error):
            raise state_error()
        try:
            os.unlink(ticket_name, dir_fd=directory_fd)
        except FileNotFoundError:
            pass
        except OSError as error:
            raise state_error() from error
        return True
    finally:
        _release_lock(lock)


async def complete_workspace_ticket_cleanup(cleanup: Callable[[], bool]) -> None:
    """Finish ticket cleanup before relaying one or more request cancellations."""
    task = asyncio.create_task(_retry_ticket_cleanup(cleanup))
    cancellation: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as error:
            cancellation = error
    task.result()
    if cancellation is not None:
        raise cancellation


async def _retry_ticket_cleanup(cleanup: Callable[[], bool]) -> None:
    while not cleanup():
        await asyncio.sleep(0.01)


__all__ = [
    "claim_workspace_execution",
    "complete_workspace_ticket",
    "complete_workspace_ticket_cleanup",
    "enqueue_workspace_ticket",
]
