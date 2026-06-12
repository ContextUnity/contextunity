"""Grid preferences POST + SqlitePrefs (WS-4)."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.tokens import ContextToken
from grid_view_spec.types.host import GridPrefs
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.testclient import TestClient

from contextunity.forge.dashboard.host import SqlitePrefs
from contextunity.forge.dashboard.routes import routes


@pytest.fixture
def prefs_db(tmp_path: Path) -> SqlitePrefs:
    return SqlitePrefs(tmp_path / "grid_prefs.sqlite")


def test_sqlite_prefs_roundtrip(prefs_db: SqlitePrefs) -> None:
    prefs = GridPrefs(col_presets={"default": {"order": ["a", "b"]}}, searches=("q1",))
    prefs_db.save("subject-1", "forge_traces", prefs)
    loaded = prefs_db.get("subject-1", "forge_traces")
    assert loaded.col_presets == {"default": {"order": ("a", "b")}}
    assert loaded.searches == prefs.searches


def _prefs_app(*, token: ContextToken | None = None) -> Starlette:
    prefs_route = next(r for r in routes if getattr(r, "name", None) == "api_grid_preferences")

    if token is None:
        return Starlette(routes=[prefs_route])

    class _InjectToken(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            request.state.forge_token = token
            return await call_next(request)

    return Starlette(routes=[prefs_route], middleware=[Middleware(_InjectToken)])


def test_save_grid_prefs_requires_auth() -> None:
    client = TestClient(_prefs_app(), raise_server_exceptions=False)
    resp = client.post(
        "/grid/preferences/",
        json={"grid_id": "forge_traces", "colPresets": {}, "searches": []},
    )
    assert resp.status_code == 401


def test_save_grid_prefs_persists(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sqlite = SqlitePrefs(tmp_path / "prefs.sqlite")
    monkeypatch.setattr(
        "contextunity.forge.dashboard.host.default_sqlite_prefs",
        lambda: sqlite,
    )
    token = ContextToken(
        token_id="tok-1",
        permissions=("admin:read",),
        user_id="user-42",
    )
    client = TestClient(_prefs_app(token=token))
    resp = client.post(
        "/grid/preferences/",
        json={
            "grid_id": "forge_traces",
            "colPresets": {"mine": {"visibility": {"a": True}}},
            "searches": ["hello"],
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    stored = sqlite.get("user-42", "forge_traces")
    assert "mine" in stored.col_presets
    assert stored.searches == ("hello",)
