"""Bounded live-source inspection for exact current Code Map symbols."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path

from contextunity.core.types import JsonDict

from .exceptions import LocalEvidenceInvariantError
from .identity import LocalWorkspace

_MAX_SOURCE_LINES = 200
_MAX_SOURCE_BYTES = 16 * 1024
_MAX_SOURCE_FILE_BYTES = 8 * 1024 * 1024


def _capture_source(path: Path) -> tuple[bytes, str] | None:
    """Capture and verify one bounded source-file generation."""
    try:
        with path.open("rb") as handle:
            before = os.fstat(handle.fileno())
            data = handle.read(_MAX_SOURCE_FILE_BYTES + 1)
            after = os.fstat(handle.fileno())
        current = path.stat()
    except OSError:
        return None
    identity = (
        before.st_dev,
        before.st_ino,
        before.st_size,
        before.st_mtime_ns,
        before.st_ctime_ns,
    )
    current_identity = (
        current.st_dev,
        current.st_ino,
        current.st_size,
        current.st_mtime_ns,
        current.st_ctime_ns,
    )
    if (
        len(data) > _MAX_SOURCE_FILE_BYTES
        or len(data) != before.st_size
        or identity
        != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
        or current_identity != identity
    ):
        return None
    return data, hashlib.sha256(data).hexdigest()


def _stale_source(result: JsonDict, status: str) -> JsonDict:
    result["status"] = "stale"
    result["source"] = None
    result["source_status"] = status
    result["symbol_status"] = "stale_candidate"
    result["relationships_status"] = "stale"
    result["refresh_required"] = True
    result["remedy"] = "Refresh the Code Map before using source or relationship evidence"
    return result


def attach_source(
    connection: sqlite3.Connection,
    workspace: LocalWorkspace,
    result: JsonDict,
    *,
    context_lines: int,
) -> JsonDict:
    """Attach one digest-verified source window to a resolved symbol result."""
    symbol = result.get("symbol")
    if not isinstance(symbol, dict):
        return result
    raw_path = symbol.get("path")
    raw_line = symbol.get("line")
    if not isinstance(raw_path, str) or not isinstance(raw_line, int) or raw_line < 1:
        raise LocalEvidenceInvariantError("Resolved Code Map symbol has invalid source coordinates")

    root = workspace.root.resolve(strict=True)
    try:
        source_path = (root / raw_path).resolve(strict=True)
        source_path.relative_to(root)
    except OSError:
        return _stale_source(result, "source_unavailable")
    except ValueError as error:
        raise LocalEvidenceInvariantError(
            "Resolved Code Map source escapes the workspace"
        ) from error
    stored = connection.execute("SELECT digest FROM files WHERE path = ?", (raw_path,)).fetchone()
    if stored is None or not isinstance(stored[0], str):
        raise LocalEvidenceInvariantError("Resolved Code Map source has no indexed digest")
    captured = _capture_source(source_path)
    if captured is None:
        return _stale_source(result, "source_changed")
    source_bytes, current_digest = captured
    if current_digest != stored[0]:
        return _stale_source(result, "digest_mismatch")

    try:
        source_text = source_bytes.decode("utf-8")
    except UnicodeError:
        return _stale_source(result, "source_invalid_encoding")
    lines = source_text.splitlines()
    next_row = connection.execute(
        "SELECT min(line) FROM nodes WHERE path = ? AND line > ?",
        (raw_path, raw_line),
    ).fetchone()
    next_line = next_row[0] if next_row is not None else None
    details = symbol.get("details")
    source_start = details.get("source_start_line") if isinstance(details, dict) else None
    raw_end_line = symbol.get("end_line")
    if isinstance(source_start, int) and source_start >= 1:
        raw_line = source_start
    natural_end = (
        raw_end_line
        if symbol.get("language") == "python"
        and isinstance(raw_end_line, int)
        and raw_end_line >= raw_line
        else int(next_line) - 1
        if isinstance(next_line, int)
        else len(lines)
    )
    symbol_end = min(len(lines), raw_line + _MAX_SOURCE_LINES - 1, natural_end)
    start_line = max(1, raw_line - context_lines)
    end_line = min(
        len(lines),
        symbol_end + context_lines,
        natural_end,
        start_line + _MAX_SOURCE_LINES - 1,
    )
    selected = lines[start_line - 1 : end_line]
    source = "\n".join(selected)
    encoded = source.encode("utf-8")
    truncated = symbol_end < natural_end
    if len(encoded) > _MAX_SOURCE_BYTES:
        encoded = encoded[:_MAX_SOURCE_BYTES]
        source = encoded.decode("utf-8", errors="ignore")
        truncated = True
    result["source"] = {
        "path": raw_path,
        "start_line": start_line,
        "end_line": end_line,
        "content": source,
        "digest": current_digest,
        "truncated": truncated,
    }
    return result


__all__ = ["attach_source"]
