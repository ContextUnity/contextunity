from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path


def probe_write_lock(connection: sqlite3.Connection, db_path: str | Path, locked: list[bool]) -> sqlite3.Connection:
    """Record, at each data statement of ``connection``, whether another connection is kept from writing."""

    def _probe(statement: str) -> None:
        if statement.startswith(("SELECT", "INSERT", "UPDATE")):
            with closing(sqlite3.connect(db_path, timeout=0)) as other:
                try:
                    _ = other.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError:
                    locked.append(True)
                else:
                    locked.append(False)

    connection.set_trace_callback(_probe)
    return connection
