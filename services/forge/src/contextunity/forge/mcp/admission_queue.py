"""Secure FIFO snapshot tickets inside the MCP admission directory."""

from __future__ import annotations

import asyncio
import fcntl
import os
import re
import secrets
import stat
from collections.abc import Callable
from typing import Final

_FILE_FLAGS: Final = os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW
_QUEUE_LOCK_NAME: Final = "snapshot-queue.lock"
_TICKET_PATTERN: Final = re.compile(
    r"^snapshot-ticket-(?P<sequence>[0-9]{20})-(?P<pid>[0-9]+)-(?P<start>[0-9]+)-(?P<token>[0-9a-f]{32})$"
)


def _open_file(directory_fd: int, name: str, state_error: Callable[[], Exception]) -> int:
    created = False
    try:
        try:
            descriptor = os.open(
                name,
                _FILE_FLAGS | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=directory_fd,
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
            or metadata.st_size != 0
        ):
            os.close(descriptor)
            raise state_error()
        return descriptor
    except OSError as error:
        raise state_error() from error


def _queue_lock(
    directory_fd: int,
    state_error: Callable[[], Exception],
) -> int | None:
    descriptor = _open_file(directory_fd, _QUEUE_LOCK_NAME, state_error)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        return None
    except OSError as error:
        os.close(descriptor)
        raise state_error() from error
    return descriptor


def _release_queue_lock(descriptor: int) -> None:
    try:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _ticket_entries(
    directory_fd: int,
    state_error: Callable[[], Exception],
) -> list[tuple[int, int, int, str]]:
    entries: list[tuple[int, int, int, str]] = []
    try:
        names = os.listdir(directory_fd)
    except OSError as error:
        raise state_error() from error
    for name in names:
        if not name.startswith("snapshot-ticket-"):
            continue
        match = _TICKET_PATTERN.fullmatch(name)
        if match is None:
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
        entries.append(
            (
                int(match["sequence"]),
                int(match["pid"]),
                int(match["start"]),
                name,
            )
        )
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
    pid = os.getpid()
    identity = _process_identity(pid, state_error)
    if identity is None:
        raise state_error()
    _state, start_time = identity
    return pid, start_time


def _reap_dead_tickets(
    directory_fd: int,
    state_error: Callable[[], Exception],
) -> list[tuple[int, int, int, str]]:
    live: list[tuple[int, int, int, str]] = []
    for sequence, pid, start_time, name in _ticket_entries(directory_fd, state_error):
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


def _create_ticket(
    directory_fd: int,
    sequence: int,
    state_error: Callable[[], Exception],
) -> str:
    if sequence >= 10**20:
        raise state_error()
    pid, start_time = _current_owner(state_error)
    name = f"snapshot-ticket-{sequence:020d}-{pid}-{start_time}-{secrets.token_hex(16)}"
    descriptor = _open_file(directory_fd, name, state_error)
    os.close(descriptor)
    return name


def enqueue_snapshot_ticket(directory_fd: int, state_error: Callable[[], Exception]) -> str | None:
    """Create one empty owner ticket in FIFO order, or retry if the queue is busy."""
    lock = _queue_lock(directory_fd, state_error)
    if lock is None:
        return None
    try:
        tickets = _reap_dead_tickets(directory_fd, state_error)
        sequence = max((ticket[0] for ticket in tickets), default=0) + 1
        return _create_ticket(directory_fd, sequence, state_error)
    finally:
        _release_queue_lock(lock)


def claim_snapshot_global(
    directory_fd: int,
    ticket_name: str,
    acquire_global: Callable[[], int | None],
    state_error: Callable[[], Exception],
) -> int | None:
    """Reserve a global slot only when ``ticket_name`` is the live FIFO head."""
    lock = _queue_lock(directory_fd, state_error)
    if lock is None:
        return None
    try:
        tickets = _reap_dead_tickets(directory_fd, state_error)
        if not tickets or tickets[0][3] != ticket_name:
            return None
        descriptor = acquire_global()
        if descriptor is None:
            return None
        try:
            os.unlink(ticket_name, dir_fd=directory_fd)
        except OSError as error:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)
            raise state_error() from error
        return descriptor
    finally:
        _release_queue_lock(lock)


def acquire_generic_global(
    directory_fd: int,
    acquire_global: Callable[[], int | None],
    state_error: Callable[[], Exception],
) -> int | None:
    """Fail fast while a live snapshot ticket is queued or the queue is changing."""
    lock = _queue_lock(directory_fd, state_error)
    if lock is None:
        return None
    try:
        if _reap_dead_tickets(directory_fd, state_error):
            return None
        return acquire_global()
    finally:
        _release_queue_lock(lock)


async def _retry_ticket_discard(discard: Callable[[], bool]) -> None:
    while not discard():
        await asyncio.sleep(0.01)


async def complete_snapshot_ticket_cleanup(discard: Callable[[], bool]) -> None:
    """Finish ticket removal before relaying one or more request cancellations."""
    cleanup = asyncio.create_task(_retry_ticket_discard(discard))
    cancellation: asyncio.CancelledError | None = None
    while not cleanup.done():
        try:
            await asyncio.shield(cleanup)
        except asyncio.CancelledError as error:
            cancellation = error
    cleanup.result()
    if cancellation is not None:
        raise cancellation


def discard_snapshot_ticket(
    directory_fd: int,
    ticket_name: str,
    state_error: Callable[[], Exception],
) -> bool:
    """Remove this process's cancelled ticket; ``False`` asks the caller to retry."""
    lock = _queue_lock(directory_fd, state_error)
    if lock is None:
        return False
    try:
        tickets = _reap_dead_tickets(directory_fd, state_error)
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
        _release_queue_lock(lock)
