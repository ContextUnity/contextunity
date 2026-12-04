"""Forge GridViewHost — Starlette request adapter with SQLite prefs."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from contextunity.core.types import is_object_list
from grid_view_spec.backends.starlette.host import StarletteGridViewHost
from grid_view_spec.types.host import GridPrefs, GridViewHostConfig
from grid_view_spec.types.json import JsonObject, JsonScalar, empty_json_map
from grid_view_spec.types.wire import is_wire_mapping
from grid_view_spec.validate.wire import wire_json_object
from starlette.requests import Request

from contextunity.forge.auth.middleware import get_token_from_request
from contextunity.forge.config import get_config
from contextunity.forge.dashboard.grid_i18n import forge_grid_translate

if TYPE_CHECKING:
    from jinja2 import Environment

_LOGICAL_GRID_ROUTES = frozenset({"export_pdf", "export_xlsx", "lazy"})


def _parse_col_presets(raw: str) -> JsonObject:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return empty_json_map()
    if not is_wire_mapping(parsed):
        return empty_json_map()
    presets: JsonObject = empty_json_map()
    for key, value in parsed.items():
        presets[str(key)] = wire_json_object(value)
    return presets


def _parse_searches(raw: str) -> tuple[JsonScalar, ...]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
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
    """SQLite-backed grid preference storage (replaces in-process MemoryPrefs)."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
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
            self._conn.commit()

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

    def save(self, subject_id: str, grid_id: str, prefs: GridPrefs) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO grid_prefs (subject_id, grid_id, col_presets, searches)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(subject_id, grid_id) DO UPDATE SET
                    col_presets = excluded.col_presets,
                    searches = excluded.searches
                """,
                (
                    subject_id,
                    grid_id,
                    json.dumps(prefs.col_presets, ensure_ascii=False),
                    json.dumps(list(prefs.searches), ensure_ascii=False),
                ),
            )
            self._conn.commit()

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


class ForgeGridViewHost(StarletteGridViewHost):
    """Starlette host with SQLite prefs and Jinja2 host-template rendering."""

    def __init__(
        self,
        request: Request,
        *,
        prefs: SqlitePrefs | None = None,
        jinja_env: Environment | None = None,
        config: GridViewHostConfig | None = None,
    ) -> None:
        super().__init__(request, config=config)
        self._forge_request: Request = request
        self.prefs = prefs or default_sqlite_prefs()
        self._jinja_env = jinja_env

    def translate(self, key: str, /) -> str:
        return forge_grid_translate(key)

    def template_exists(self, name: str, /) -> bool:
        if self._jinja_env is None:
            return False
        try:
            self._jinja_env.get_template(name)
            return True
        except Exception:
            return False

    def render_host_template(self, name: str, context: JsonObject, /) -> str:
        if self._jinja_env is None:
            return ""
        template = self._jinja_env.get_template(name)
        return template.render(request=self._forge_request, **context)

    def url_for(self, route: str, /, **params: str) -> str:
        """Map grid-view logical routes to Forge Starlette named routes."""
        if route == "grid_prefs":
            url_for_fn = getattr(self._forge_request, "url_for", None)
            if url_for_fn is not None:
                try:
                    return str(url_for_fn("api_grid_preferences"))
                except Exception:
                    return "/grid/preferences/"
            return "/grid/preferences/"
        if route in _LOGICAL_GRID_ROUTES:
            return ""
        url_for_fn = getattr(self._forge_request, "url_for", None)
        if url_for_fn is None:
            return super().url_for(route, **params)
        try:
            return str(url_for_fn(route, **params))
        except Exception:
            from urllib.parse import urlencode

            base = f"/{route}"
            if not params:
                return base
            return f"{base}?{urlencode(sorted(params.items()))}"

    def current_subject_id(self) -> str | None:
        token = get_token_from_request(self._forge_request)
        if token is None:
            return None
        if token.user_id:
            return str(token.user_id)
        return str(token.token_id)


__all__ = [
    "ForgeGridViewHost",
    "SqlitePrefs",
    "default_sqlite_prefs",
]
