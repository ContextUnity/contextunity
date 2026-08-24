"""Private extensions owner."""

from __future__ import annotations

from collections.abc import Sequence


def _extension_statements() -> list[str]:
    """Extensions required by Brain — need superuser privileges.

    These are separated from table DDL because they may require
    elevated privileges. If they fail, ensure_schema logs a clear
    message instead of aborting all table creation.
    """
    return [
        "CREATE EXTENSION IF NOT EXISTS vector;",
        "CREATE EXTENSION IF NOT EXISTS ltree;",
        "CREATE EXTENSION IF NOT EXISTS pgcrypto;",
    ]


def build_extension_sql() -> Sequence[str]:
    """Return CREATE EXTENSION statements (require superuser)."""
    return _extension_statements()


__all__ = ("build_extension_sql",)
