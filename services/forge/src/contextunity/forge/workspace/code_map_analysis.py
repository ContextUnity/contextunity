"""Sandboxed expert read-only SQL analysis for the disposable Code Map."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable

from .code_map.index_types import JsonObject, JsonValue, normalize_json
from .exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceQueryTimeoutError,
    LocalEvidenceUnavailableError,
)

_MAX_SQL_CHARS = 4096
_MAX_COLUMNS = 20
_MAX_RESPONSE_BYTES = 128 * 1024
_PROGRESS_INTERVAL = 100
_MAX_PROGRESS_CALLBACKS = 5_000
_MAX_SECONDS = 2.0
_TABLES = {
    "edge_relations",
    "edges",
    "errors",
    "files",
    "metadata",
    "nodes",
    "resolution_coverage",
}
_FUNCTIONS = {
    "abs",
    "avg",
    "coalesce",
    "count",
    # Exclude accumulating text aggregates: SQLite builds their full value before fetchmany.
    "ifnull",
    "json_array_length",
    "json_extract",
    "length",
    "lower",
    "max",
    "min",
    "nullif",
    "round",
    "substr",
    "sum",
    "total",
    "upper",
}


def _authorizer() -> Callable[[int, str | None, str | None, str | None, str | None], int]:
    allowed_actions = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    recursive = getattr(sqlite3, "SQLITE_RECURSIVE", None)
    if isinstance(recursive, int):
        allowed_actions.add(recursive)

    def authorize(
        action: int,
        argument_one: str | None,
        argument_two: str | None,
        database: str | None,
        _trigger: str | None,
    ) -> int:
        if action not in allowed_actions:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_READ and database is not None and argument_one not in _TABLES:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            function_name = (argument_two or argument_one or "").casefold()
            if function_name not in _FUNCTIONS:
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    return authorize


def _bounded_value(value: object) -> JsonValue:
    if isinstance(value, bytes):
        raise LocalEvidenceInvalidArgumentError("Graph analysis cannot return binary values")
    return normalize_json(value)


def analyze_graph(
    connection: sqlite3.Connection,
    sql: str,
    *,
    limit: int,
    progress_handler: Callable[[], int] | None = None,
    progress_opcodes: int = _PROGRESS_INTERVAL,
    deadline_exceeded: Callable[[], bool] | None = None,
) -> JsonObject:
    """Execute one bounded read-only SELECT/WITH query against allowlisted graph tables."""
    normalized = sql.strip()
    if not normalized or len(normalized) > _MAX_SQL_CHARS:
        raise LocalEvidenceInvalidArgumentError(
            f"analysis_sql must be 1-{_MAX_SQL_CHARS} characters"
        )
    first = normalized.split(None, 1)[0].casefold()
    if first not in {"select", "with"}:
        raise LocalEvidenceInvalidArgumentError("Graph analysis accepts only SELECT or WITH")

    callbacks = 0
    deadline = time.monotonic() + _MAX_SECONDS

    def progress() -> int:
        nonlocal callbacks
        if progress_handler is not None and progress_handler():
            return 1
        callbacks += 1
        return int(callbacks > _MAX_PROGRESS_CALLBACKS or time.monotonic() > deadline)

    connection.set_authorizer(_authorizer())
    connection.set_progress_handler(progress, _PROGRESS_INTERVAL)
    try:
        try:
            cursor = connection.execute(normalized)
            if cursor.description is None:
                raise LocalEvidenceInvalidArgumentError("Graph analysis must return rows")
            columns = [str(item[0]) for item in cursor.description]
            if len(columns) > _MAX_COLUMNS:
                raise LocalEvidenceInvalidArgumentError(
                    f"Graph analysis returns at most {_MAX_COLUMNS} columns"
                )
            raw_rows = cursor.fetchmany(limit + 1)
        except sqlite3.DatabaseError as error:
            message = str(error).casefold()
            if "interrupted" in message:
                if deadline_exceeded is not None and deadline_exceeded():
                    raise LocalEvidenceQueryTimeoutError() from error
                raise LocalEvidenceUnavailableError(
                    "Graph analysis exceeded its execution budget"
                ) from error
            raise LocalEvidenceInvalidArgumentError("Graph analysis query was rejected") from error
    finally:
        if progress_handler is None:
            connection.set_progress_handler(None, 0)
        else:
            connection.set_progress_handler(progress_handler, progress_opcodes)
        connection.set_authorizer(None)

    rows: list[list[JsonValue]] = []
    consumed = 0
    truncated = len(raw_rows) > limit
    for raw_row in raw_rows[:limit]:
        row = [_bounded_value(value) for value in raw_row]
        encoded_size = len(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode())
        if consumed + encoded_size > _MAX_RESPONSE_BYTES:
            truncated = True
            break
        rows.append(row)
        consumed += encoded_size
    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "query_digest": hashlib.sha256(normalized.encode()).hexdigest(),
    }


__all__ = ["analyze_graph"]
