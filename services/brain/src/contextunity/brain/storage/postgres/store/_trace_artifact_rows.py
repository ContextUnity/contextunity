"""PostgreSQL row helpers for protected execution-trace artifacts."""

from __future__ import annotations

from contextunity.core.types import JsonDict


def row_blobs(row: JsonDict) -> tuple[object, object]:
    """Return envelope and archive JSON blobs from one artifact row."""
    return row.get("protected_envelope"), row.get("archive_receipt")


__all__ = ["row_blobs"]
