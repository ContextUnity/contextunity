"""Typed helpers for sqlite3 row access in Shield DB code."""

from __future__ import annotations

import sqlite3
from typing import Protocol, runtime_checkable

from contextunity.shield.exceptions import ShieldValidationError

SqlRow = tuple[object, ...]


@runtime_checkable
class SqlExecuteCallable(Protocol):
    """Callable surface for ``sqlite3.Connection.execute``."""

    def __call__(self, sql: str, parameters: tuple[object, ...] = (), /) -> object: ...


@runtime_checkable
class SqlCursorProtocol(Protocol):
    """Minimal cursor surface for typed row reads."""

    def fetchone(self) -> object | None: ...

    def fetchall(self) -> list[object]: ...


def _coerce_row(raw: object) -> SqlRow:
    """Convert a sqlite3.Row to a plain tuple."""
    if not isinstance(raw, sqlite3.Row):
        raise ShieldValidationError("sqlite row must be sqlite3.Row")
    values: list[object] = [raw[index] for index in range(len(raw))]
    return tuple(values)


def _cursor(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> SqlCursorProtocol:
    """Execute SQL and return a cursor with typed fetch methods."""
    execute = getattr(conn, "execute", None)
    if not isinstance(execute, SqlExecuteCallable):
        raise ShieldValidationError("sqlite connection missing execute()")
    cursor_obj = execute(sql, params)
    if not isinstance(cursor_obj, SqlCursorProtocol):
        raise ShieldValidationError("sqlite execute() did not return a cursor")
    return cursor_obj


def fetch_one(
    conn: sqlite3.Connection,
    sql: str,
    params: tuple[object, ...] = (),
) -> SqlRow | None:
    """Run a query and return the first row as a tuple, or ``None``."""
    row_raw = _cursor(conn, sql, params).fetchone()
    if row_raw is None:
        return None
    return _coerce_row(row_raw)


def fetch_all(
    conn: sqlite3.Connection,
    sql: str,
    params: tuple[object, ...] = (),
) -> list[SqlRow]:
    """Run a query and return all rows as tuples."""
    return [_coerce_row(row) for row in _cursor(conn, sql, params).fetchall()]


def sql_text(row: SqlRow, index: int = 0) -> str:
    """Return a string column from a sqlite row."""
    value = row[index]
    if isinstance(value, str):
        return value
    raise ShieldValidationError(f"expected str at column {index}, got {type(value).__name__}")


def sql_optional_text(row: SqlRow, index: int = 0) -> str | None:
    """Return an optional string column from a sqlite row."""
    value = row[index]
    if value is None:
        return None
    if isinstance(value, str):
        return value
    raise ShieldValidationError(f"expected str|None at column {index}, got {type(value).__name__}")


def sql_bytes(row: SqlRow, index: int = 0) -> bytes:
    """Return a bytes column from a sqlite row."""
    value = row[index]
    if isinstance(value, bytes):
        return value
    if isinstance(value, memoryview):
        return value.tobytes()
    raise ShieldValidationError(f"expected bytes at column {index}, got {type(value).__name__}")


def sql_int(row: SqlRow, index: int = 0) -> int:
    """Return an integer column from a sqlite row."""
    value = row[index]
    if isinstance(value, bool):
        raise ShieldValidationError(f"expected int at column {index}, got bool")
    if isinstance(value, int):
        return value
    raise ShieldValidationError(f"expected int at column {index}, got {type(value).__name__}")


def sql_float(row: SqlRow, index: int = 0) -> float:
    """Return a float column from a sqlite row."""
    value = row[index]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise ShieldValidationError(f"expected float at column {index}, got {type(value).__name__}")


__all__ = [
    "SqlRow",
    "fetch_all",
    "fetch_one",
    "sql_bytes",
    "sql_float",
    "sql_int",
    "sql_optional_text",
    "sql_text",
]
