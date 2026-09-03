"""Bounded redacted diagnostics for local MCP child-process failures."""

from __future__ import annotations

import os
from pathlib import Path

from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.core.logging import redact_secrets

_MAX_DIAGNOSTIC_BYTES = 4 * 1024
_MAX_DIAGNOSTIC_CHARS = 1_024


def child_startup_diagnostic(log_path: Path) -> str:
    """Return the bounded, redacted tail of a private child stderr log."""
    try:
        descriptor = _runtime_files.open_secure_fd(log_path, os.O_RDONLY)
    except (OSError, RuntimeError):
        return "unavailable"
    try:
        end = os.lseek(descriptor, 0, os.SEEK_END)
        _ = os.lseek(descriptor, max(0, end - _MAX_DIAGNOSTIC_BYTES), os.SEEK_SET)
        payload = os.read(descriptor, _MAX_DIAGNOSTIC_BYTES)
    except OSError:
        return "unavailable"
    finally:
        os.close(descriptor)
    normalized = " ".join(redact_secrets(payload.decode("utf-8", errors="replace")).split())
    if len(normalized) > _MAX_DIAGNOSTIC_CHARS:
        normalized = "..." + normalized[-(_MAX_DIAGNOSTIC_CHARS - 3) :]
    return normalized or "no output"
