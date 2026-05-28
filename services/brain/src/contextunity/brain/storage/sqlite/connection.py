"""SQLite connection lifecycle management."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)

try:
    sqlite_vec = __import__("sqlite_vec")
except ImportError:
    sqlite_vec = None


class SqliteConnectionMixin:
    """Provides ``_get_connection()`` for domain mixins.

    Handles sqlite_vec extension loading, WAL mode, and row factory.
    """

    db_path: Path = Path()
    vector_dim: int = 0

    def _get_connection(self) -> sqlite3.Connection:
        """get connection.

        Returns:
            sqlite3.Connection: An instance of sqlite3.Connection.
        """
        db = sqlite3.connect(str(self.db_path), check_same_thread=False)
        db.execute("PRAGMA journal_mode=WAL;")
        db.execute("PRAGMA foreign_keys=ON;")
        db.enable_load_extension(True)
        if sqlite_vec is not None:
            sqlite_vec.load(db)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def has_sqlite_vec() -> bool:
        """Check if the sqlite vec condition is satisfied.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        return sqlite_vec is not None


__all__ = ["SqliteConnectionMixin"]
