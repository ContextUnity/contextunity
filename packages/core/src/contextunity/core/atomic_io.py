"""Owner-only atomic file write helpers for secret and configuration files."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from contextunity.core.exceptions import ConfigurationError


def write_atomic_bytes(
    path: Path,
    data: bytes,
    *,
    mode: int = 0o600,
    dir_mode: int = 0o700,
) -> None:
    """Write ``data`` to ``path`` atomically with ``mode`` set before content is written."""
    if path.is_symlink():
        raise ConfigurationError(f"Refusing to write to symlink target: {path}", code="CONFIGURATION_ERROR")
    path.parent.mkdir(parents=True, exist_ok=True, mode=dir_mode)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            os.chmod(temporary, mode)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_atomic_text(
    path: Path,
    content: str,
    *,
    encoding: str = "utf-8",
    mode: int = 0o600,
    dir_mode: int = 0o700,
) -> None:
    """Write ``content`` to ``path`` atomically with ``mode`` set before content is written."""
    write_atomic_bytes(path, content.encode(encoding), mode=mode, dir_mode=dir_mode)


__all__ = ["write_atomic_bytes", "write_atomic_text"]
