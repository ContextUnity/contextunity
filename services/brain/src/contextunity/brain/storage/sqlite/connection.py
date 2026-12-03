"""SQLite connection lifecycle management."""

from __future__ import annotations

import asyncio
import contextvars
import functools
import importlib
import inspect
import sqlite3
import types
from collections.abc import AsyncGenerator, Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncContextManager, Literal

from contextunity.core import get_contextunit_logger

from contextunity.brain.storage.tenant_context import require_concrete_tenant_id

from .codecs import utc_instant_text

logger = get_contextunit_logger(__name__)

_sqlite_vec_module: types.ModuleType | None
try:
    _sqlite_vec_module = importlib.import_module("sqlite_vec")
except ImportError:
    _sqlite_vec_module = None

# One process-wide worker keeps every SQLite call serialized, as it was on the
# event loop, and opens, uses, and closes each per-call connection on one thread.
_SQLITE_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="brain-sqlite")
_ON_SQLITE_WORKER: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "brain_sqlite_worker", default=False
)
_OFF_LOOP_ATTR = "__sqlite_off_loop__"


def _off_loop[**Params, Result](
    method: Callable[Params, Coroutine[object, object, Result]],
) -> Callable[Params, Coroutine[object, object, Result]]:
    @functools.wraps(method)
    async def wrapper(*args: Params.args, **kwargs: Params.kwargs) -> Result:
        if _ON_SQLITE_WORKER.get():
            return await method(*args, **kwargs)

        def drive() -> Result:
            """Run the storage coroutine to completion on the worker thread."""
            _ = _ON_SQLITE_WORKER.set(True)
            coroutine = method(*args, **kwargs)
            try:
                _ = coroutine.send(None)
            except StopIteration as done:
                result: Result = done.value
                return result
            coroutine.close()
            raise RuntimeError(
                f"SQLite storage coroutine {method.__qualname__} awaited non-storage work"
            )

        return await asyncio.get_running_loop().run_in_executor(
            _SQLITE_WORKER, contextvars.copy_context().run, drive
        )

    setattr(wrapper, _OFF_LOOP_ATTR, True)
    return wrapper


def run_coroutine_methods_off_loop[Owner: type](owner: Owner) -> Owner:
    """Route every coroutine method of ``owner`` through the SQLite worker thread.

    Each ``async def`` method visible on ``owner`` (own or inherited, not yet
    routed) is replaced on ``owner`` by a wrapper that runs the blocking body
    on the shared worker and suspends the caller's event loop meanwhile. Nested
    storage calls made on the worker run inline. A body that awaits anything
    other than storage coroutines fails with ``RuntimeError``.
    """
    for name in dir(owner):
        member = inspect.getattr_static(owner, name)
        if (
            inspect.isfunction(member)
            and inspect.iscoroutinefunction(member)
            and not getattr(member, _OFF_LOOP_ATTR, False)
        ):
            setattr(owner, name, _off_loop(member))
    return owner


class _ClosingSqliteConnection(sqlite3.Connection):
    """Close per-call connections after a ``with`` block commits or rolls back."""

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: types.TracebackType | None,
    ) -> Literal[False]:
        try:
            _ = super().__exit__(exc_type, exc_value, traceback)
        except BaseException as primary:
            try:
                self.close()
            except BaseException as cleanup:
                raise primary.with_traceback(primary.__traceback__) from cleanup
            raise
        else:
            try:
                self.close()
            except BaseException as cleanup:
                if exc_value is not None:
                    raise exc_value.with_traceback(traceback) from cleanup
                raise
        return False


class SqliteConnectionMixin:
    """Provides ``_get_connection()`` for domain mixins.

    Handles sqlite_vec extension loading and row factory. Every coroutine
    method of a subclass runs on the shared SQLite worker thread.
    """

    db_path: Path = Path()
    vector_dim: int = 0

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        _ = run_coroutine_methods_off_loop(cls)

    def _get_connection(self, *, load_vector: bool = True) -> sqlite3.Connection:
        """Open a SQLite connection with foreign keys and optional vector load.

        Registers the deterministic SQL function ``cu_utc(text)`` that every
        timestamp comparison and ordering uses (see ``utc_instant_text``).

        Args:
            load_vector: Load ``sqlite_vec`` when its module is available;
                extension loading is enabled only while that load runs.

        Returns:
            Connection with named-column rows; callers close it.
        """
        db = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            factory=_ClosingSqliteConnection,
            timeout=30.0,
        )
        try:
            _ = db.execute("PRAGMA foreign_keys=ON;")
            db.create_function("cu_utc", 1, utc_instant_text, deterministic=True)
            load_ext = getattr(_sqlite_vec_module, "load", None) if load_vector else None
            if callable(load_ext):
                db.enable_load_extension(True)
                try:
                    _ = load_ext(db)
                finally:
                    db.enable_load_extension(False)
            db.row_factory = sqlite3.Row
        except BaseException as primary:
            try:
                db.close()
            except BaseException as cleanup:
                raise primary.with_traceback(primary.__traceback__) from cleanup
            raise
        return db

    def get_sqlite_connection(self) -> sqlite3.Connection:
        """Public connection accessor for internal admin and reporting adapters."""
        return self._get_connection()

    @staticmethod
    def has_sqlite_vec() -> bool:
        """Report whether the optional ``sqlite_vec`` module imported.

        Returns:
            ``True`` when the module is available for extension loading.
        """
        return _sqlite_vec_module is not None

    def vector_backend_available(self) -> bool:
        """Report whether this local backend can run sqlite-vec similarity queries."""
        return self.has_sqlite_vec()

    async def tenant_connection(
        self, tenant_id: str, user_id: str | None = None
    ) -> AsyncContextManager[sqlite3.Connection]:
        """Yield a SQLite connection (no RLS — tenant scope is application-level)."""
        _ = require_concrete_tenant_id(tenant_id), user_id

        @asynccontextmanager
        async def _ctx() -> AsyncGenerator[sqlite3.Connection]:
            conn = self._get_connection()
            try:
                yield conn
            except BaseException as primary:
                try:
                    conn.close()
                except BaseException as cleanup:
                    raise primary.with_traceback(primary.__traceback__) from cleanup
                raise
            else:
                conn.close()

        return _ctx()

    # The caller opens, uses, and closes this connection on its own thread.
    setattr(tenant_connection, _OFF_LOOP_ATTR, True)


__all__ = ["SqliteConnectionMixin", "run_coroutine_methods_off_loop"]
