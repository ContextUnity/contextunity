"""Saved grid views of Forge operators: their SQLite store and their owner."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_list
from grid_view_spec.types.host import GridPrefs
from grid_view_spec.types.json import JsonObject, JsonScalar, is_json_object
from starlette.requests import Request

from contextunity.forge.auth.middleware import get_token_from_request
from contextunity.forge.config import get_config


def _parse_col_presets(raw: str) -> JsonObject:
    """The stored presets as the browser wrote them; each is a list of columns or an object."""
    try:
        parsed = json_loads(raw)
    except ValueError:
        return {}
    return parsed if is_json_object(parsed) else {}


def _parse_searches(raw: str) -> tuple[JsonScalar, ...]:
    try:
        parsed = json_loads(raw)
    except ValueError:
        return ()
    if not is_object_list(parsed):
        return ()
    entries = parsed
    searches: list[JsonScalar] = []
    for entry in entries:
        if isinstance(entry, (str, int, float, bool)) or entry is None:
            searches.append(entry)
    return tuple(searches)


class SqlitePrefs:
    """SQLite-backed grid preference storage (replaces in-process MemoryPrefs).

    Each operation is one autocommitted statement: SQLite commits it or rolls it back before
    the call returns, so no failed write stays pending on the shared connection.
    """

    def __init__(self, db_path: Path, *, timeout: float = 5.0) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            str(db_path), timeout=timeout, check_same_thread=False, autocommit=True
        )
        try:
            self._init_schema()
        except BaseException:
            self._conn.close()
            raise

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS grid_prefs (
                subject_id TEXT NOT NULL,
                grid_id TEXT NOT NULL,
                col_presets TEXT NOT NULL DEFAULT '{}',
                searches TEXT NOT NULL DEFAULT '[]',
                PRIMARY KEY (subject_id, grid_id)
            )
            """
        )

    def get(self, subject_id: str, grid_id: str) -> GridPrefs:
        with self._lock:
            row = self._conn.execute(
                "SELECT col_presets, searches FROM grid_prefs WHERE subject_id = ? AND grid_id = ?",
                (subject_id, grid_id),
            ).fetchone()
        if row is None:
            return GridPrefs()
        col_raw, searches_raw = row
        return GridPrefs(
            col_presets=_parse_col_presets(col_raw),
            searches=_parse_searches(searches_raw),
        )

    def save(
        self,
        subject_id: str,
        grid_id: str,
        /,
        *,
        col_presets: JsonObject | None = None,
        searches: Sequence[JsonScalar] | None = None,
    ) -> None:
        """Write only the given parts in one statement; ``None`` keeps the stored value."""
        presets_text = None if col_presets is None else json.dumps(col_presets, ensure_ascii=False)
        searches_text = None if searches is None else json.dumps(list(searches), ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO grid_prefs (subject_id, grid_id, col_presets, searches)
                VALUES (?1, ?2, coalesce(?3, '{}'), coalesce(?4, '[]'))
                ON CONFLICT(subject_id, grid_id) DO UPDATE SET
                    col_presets = coalesce(?3, col_presets),
                    searches = coalesce(?4, searches)
                """,
                (subject_id, grid_id, presets_text, searches_text),
            )

    def close(self) -> None:
        """Release the preference database connection at host shutdown."""
        with self._lock:
            self._conn.close()


_default_prefs: SqlitePrefs | None = None
_prefs_lock = threading.Lock()


def default_sqlite_prefs() -> SqlitePrefs:
    """Process singleton SqlitePrefs at the Forge ``grid_prefs.sqlite`` state path."""
    global _default_prefs
    if _default_prefs is not None:
        return _default_prefs
    with _prefs_lock:
        if _default_prefs is None:
            db_path = get_config().state_db_path("grid_prefs.sqlite")
            _default_prefs = SqlitePrefs(db_path)
        return _default_prefs


def close_default_sqlite_prefs() -> None:
    """Close and clear the process-global preference store."""
    global _default_prefs
    with _prefs_lock:
        prefs = _default_prefs
        _default_prefs = None
    if prefs is not None:
        prefs.close()


class DefaultPrefs:
    """The process store as a GridView preference store; it opens when a request first needs it."""

    def get(self, subject_id: str, grid_id: str, /) -> GridPrefs:
        return default_sqlite_prefs().get(subject_id, grid_id)

    def save(
        self,
        subject_id: str,
        grid_id: str,
        /,
        *,
        col_presets: JsonObject | None,
        searches: Sequence[JsonScalar] | None,
    ) -> None:
        default_sqlite_prefs().save(subject_id, grid_id, col_presets=col_presets, searches=searches)


def current_subject_id(request: Request) -> str | None:
    """Return the owner of the saved views: the user of the verified token, or the token itself."""
    token = get_token_from_request(request)
    if token is None:
        return None
    return str(token.user_id or token.token_id)


__all__ = [
    "DefaultPrefs",
    "SqlitePrefs",
    "close_default_sqlite_prefs",
    "current_subject_id",
    "default_sqlite_prefs",
]
