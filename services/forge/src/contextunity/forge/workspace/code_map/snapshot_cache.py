"""Private cache admission for disposable Code Map source snapshots."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError


def private_snapshot_cache(cache_dir: Path) -> Path:
    """Return a private snapshot cache beneath a non-writable artifact parent."""
    try:
        parent = os.stat(cache_dir, follow_symlinks=False)
    except OSError as error:
        raise LocalEvidenceUnavailableError("Code Map cache directory is unavailable") from error
    if (
        not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.getuid()
        or parent.st_mode & 0o022 != 0
    ):
        raise LocalEvidenceUnavailableError("Code Map cache directory is unsafe")
    snapshot_cache = cache_dir / ".code-map-snapshots"
    try:
        try:
            os.mkdir(snapshot_cache, mode=0o700)
        except FileExistsError:
            pass
        metadata = os.stat(snapshot_cache, follow_symlinks=False)
    except OSError as error:
        raise LocalEvidenceUnavailableError("Code Map snapshot cache is unavailable") from error
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077 != 0
    ):
        raise LocalEvidenceUnavailableError("Code Map snapshot cache is unsafe")
    return snapshot_cache
