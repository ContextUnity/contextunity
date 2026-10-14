"""Project-scoped OS leases for SDK executor ownership."""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import threading

from contextunity.core.config import get_core_config
from contextunity.core.sdk.client import ExecutorLease


class _FileExecutorLease:
    """Hold one nonblocking project election lock until release."""

    def __init__(self, descriptor: int) -> None:
        self._descriptor: int | None = descriptor
        self._owner_pid = os.getpid()

    def release(self) -> None:
        """Release the owned lock once, closing inherited copies without unlocking the parent."""
        with _active_leases_lock:
            descriptor = self._descriptor
            if descriptor is None:
                return
            self._descriptor = None
            _ACTIVE_LEASES.discard(self)

            if os.getpid() != self._owner_pid:
                os.close(descriptor)
                return

            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)

    def detach_after_fork(self) -> None:
        """Close an inherited descriptor without unlocking its parent's lease."""
        descriptor = self._descriptor
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
            self._descriptor = None
        self._owner_pid = -1


_ACTIVE_LEASES: set[_FileExecutorLease] = set()
_active_leases_lock = threading.RLock()


def _before_fork() -> None:
    _active_leases_lock.acquire()


def _after_fork_in_parent() -> None:
    _active_leases_lock.release()


def _after_fork_in_child() -> None:
    global _active_leases_lock

    for lease in _ACTIVE_LEASES:
        lease.detach_after_fork()
    _ACTIVE_LEASES.clear()
    _active_leases_lock = threading.RLock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(before=_before_fork, after_in_parent=_after_fork_in_parent, after_in_child=_after_fork_in_child)


def claim_executor_lease(*, project_id: str) -> ExecutorLease | None:
    """Claim the project executor lease using a nonblocking OS file lock.

    Args:
        project_id: Manifest project identity used to isolate the lock file.

    Returns:
        ExecutorLease | None: A held lease for the winner, or ``None`` when another
            process already owns this project's lease.

    Raises:
        OSError: If the runtime directory or lock file cannot be created or locked.
        ValueError: If the project identity is empty.
    """
    if not project_id.strip():
        raise ValueError("project_id must not be empty")

    runtime_dir = get_core_config().sdk_runtime_dir.expanduser().resolve()
    runtime_dir.mkdir(parents=True, exist_ok=True)
    project_key = hashlib.sha256(project_id.encode("utf-8")).hexdigest()
    lock_path = runtime_dir / f"executor-{project_key}.lock"
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0)
    with _active_leases_lock:
        descriptor = os.open(lock_path, flags, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            _ = os.close(descriptor)
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return None
            raise

        lease = _FileExecutorLease(descriptor)
        _ACTIVE_LEASES.add(lease)
    return lease
