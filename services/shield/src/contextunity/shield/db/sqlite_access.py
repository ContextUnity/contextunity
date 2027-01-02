"""Typed sqlite3 row access and worker-thread offload for Shield DB code."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from contextvars import copy_context
from functools import partial
from itertools import count
from typing import Protocol, runtime_checkable
from weakref import WeakKeyDictionary, ref

from contextunity.shield.exceptions import ShieldValidationError

SqlRow = dict[str, object]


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
    """Convert a sqlite3.Row to a name-addressable typed mapping."""
    if not isinstance(raw, sqlite3.Row):
        raise ShieldValidationError("sqlite row must be sqlite3.Row")
    return {key: raw[key] for key in raw.keys()}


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


def sql_text(row: SqlRow, column: str) -> str:
    """Return a string column from a sqlite row."""
    value = row.get(column)
    if isinstance(value, str):
        return value
    raise ShieldValidationError(f"expected str at column {column!r}, got {type(value).__name__}")


def sql_optional_text(row: SqlRow, column: str) -> str | None:
    """Return an optional string column from a sqlite row."""
    value = row.get(column)
    if value is None:
        return None
    if isinstance(value, str):
        return value
    raise ShieldValidationError(f"expected str|None at column {column!r}, got {type(value).__name__}")


def sql_bytes(row: SqlRow, column: str) -> bytes:
    """Return a bytes column from a sqlite row."""
    value = row.get(column)
    if isinstance(value, bytes):
        return value
    if isinstance(value, memoryview):
        return value.tobytes()
    raise ShieldValidationError(f"expected bytes at column {column!r}, got {type(value).__name__}")


def sql_int(row: SqlRow, column: str) -> int:
    """Return an integer column from a sqlite row."""
    value = row.get(column)
    if isinstance(value, bool):
        raise ShieldValidationError(f"expected int at column {column!r}, got bool")
    if isinstance(value, int):
        return value
    raise ShieldValidationError(f"expected int at column {column!r}, got {type(value).__name__}")


def sql_float(row: SqlRow, column: str) -> float:
    """Return a float column from a sqlite row."""
    value = row.get(column)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raise ShieldValidationError(f"expected float at column {column!r}, got {type(value).__name__}")


async def run_blocking[**P, T](operation: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Run a blocking database or key-derivation operation off the event loop.

    The operation opens and closes its own connection, because a sqlite3
    connection is bound to the thread that created it.
    """
    return await asyncio.to_thread(operation, *args, **kwargs)


class _LoopWriteQueue:
    """Writers that wait for the write slot of one event loop, in arrival order.

    Waiters are weakly referenced because a future references its loop: a strong
    reference here would keep a closed loop alive through the registry. The
    suspended caller owns its waiter.
    """

    def __init__(self) -> None:
        self._tokens: count[int] = count()
        self._waiters: dict[int, ref[asyncio.Future[None]]] = {}

    async def wait_turn(self, loop: asyncio.AbstractEventLoop) -> None:
        """Wait for the slot; a caller cancelled after receiving it passes it on."""
        waiter: asyncio.Future[None] = loop.create_future()
        token = next(self._tokens)
        self._waiters[token] = ref(waiter)
        try:
            await waiter
        except BaseException:
            _ = self._waiters.pop(token, None)
            if waiter.done() and not waiter.cancelled():
                _release_write_slot(loop)
            raise

    def grant_next(self) -> bool:
        """Give the slot to the first waiter that still waits; return whether one took it."""
        while self._waiters:
            waiter = self._waiters.pop(next(iter(self._waiters)))()
            if waiter is not None and not waiter.done():
                waiter.set_result(None)
                return True
        return False


# A loop has an entry exactly while its write slot is taken.
_write_queues: WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopWriteQueue] = WeakKeyDictionary()
_write_queues_guard = threading.Lock()


async def _acquire_write_slot(loop: asyncio.AbstractEventLoop) -> None:
    with _write_queues_guard:
        queue = _write_queues.get(loop)
        if queue is None:
            _write_queues[loop] = _LoopWriteQueue()
    if queue is not None:
        await queue.wait_turn(loop)


def _release_write_slot(loop: asyncio.AbstractEventLoop) -> None:
    with _write_queues_guard:
        queue = _write_queues[loop]
    if not queue.grant_next():
        with _write_queues_guard:
            del _write_queues[loop]


def _finish_write[T](
    loop_ref: ref[asyncio.AbstractEventLoop], caller_result: asyncio.Future[T], work: asyncio.Future[T]
) -> None:
    """Report a finished worker to its caller, if it still waits, and release the slot."""
    try:
        error = None if work.cancelled() else work.exception()
        if caller_result.done():
            return
        if work.cancelled():
            _ = caller_result.cancel()
        elif error is not None:
            caller_result.set_exception(error)
        else:
            caller_result.set_result(work.result())
    finally:
        loop = loop_ref()
        if loop is not None:
            _release_write_slot(loop)


async def run_exclusive[**P, T](operation: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Run a database write off the event loop, one at a time per event loop.

    Queued writes wait on the event loop and hold no worker thread, so reads keep
    completing. A started write keeps the slot until its worker returns, even when
    the caller is cancelled. The operation's own SQLite transaction provides
    atomicity against other processes.
    """
    loop = asyncio.get_running_loop()
    await _acquire_write_slot(loop)
    caller_result: asyncio.Future[T] = loop.create_future()
    try:
        work = loop.run_in_executor(None, partial(copy_context().run, operation, *args, **kwargs))
    except BaseException:
        _release_write_slot(loop)
        raise
    work.add_done_callback(partial(_finish_write, ref(loop), caller_result))
    return await caller_result


__all__ = [
    "SqlRow",
    "fetch_all",
    "fetch_one",
    "run_blocking",
    "run_exclusive",
    "sql_bytes",
    "sql_float",
    "sql_int",
    "sql_optional_text",
    "sql_text",
]
