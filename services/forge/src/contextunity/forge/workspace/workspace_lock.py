"""Owner-only workspace cache lock acquisition."""

from __future__ import annotations

import os
import stat
from collections.abc import Generator
from contextlib import contextmanager

from contextunity.core.exceptions import ConfigurationError

from .workspace_manifest import open_directory
from .worktree_contracts import LocalWorkspace


@contextmanager
def workspace_lock(
    workspace: LocalWorkspace, *, directory_fd: int | None = None
) -> Generator[None]:
    """Serialize publication of workspace-derived cache artifacts."""
    import fcntl

    directory = (
        os.open(f"/proc/self/fd/{directory_fd}/.", os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY)
        if directory_fd is not None
        else open_directory(workspace.cache_dir)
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
