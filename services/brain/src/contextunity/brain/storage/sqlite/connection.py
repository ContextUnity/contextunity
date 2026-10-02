"""SQLite connection lifecycle management."""

from __future__ import annotations

import importlib
import sqlite3
import types
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncContextManager, Literal

from contextunity.core import get_contextunit_logger

from contextunity.brain.storage.tenant_context import require_concrete_tenant_id

logger = get_contextunit_logger(__name__)

_sqlite_vec_module: types.ModuleType | None
try:
    _sqlite_vec_module = importlib.import_module("sqlite_vec")
except ImportError:
    _sqlite_vec_module = None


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

    Handles sqlite_vec extension loading and row factory.
    """

    db_path: Path = Path()
    vector_dim: int = 0

    def _get_connection(self, *, load_vector: bool = True) -> sqlite3.Connection:
        """Open a SQLite connection with foreign keys and optional vector load.

        Args:
            load_vector: Enable extension loading and load ``sqlite_vec`` when
                its module is available.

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
            if load_vector:
                db.enable_load_extension(True)
            if load_vector and _sqlite_vec_module is not None:
                load_ext = getattr(_sqlite_vec_module, "load", None)
                if callable(load_ext):
                    _ = load_ext(db)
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


__all__ = ["SqliteConnectionMixin"]
