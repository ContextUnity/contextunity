"""Forge serves GridViewSpec static bundles from the installed package."""

from __future__ import annotations

from grid_view_spec.backends.starlette.static import (
    GRID_STATIC_URL_PREFIX,
    LEGACY_GRID_STATIC_URL_PREFIX,
)
from starlette.testclient import TestClient

from contextunity.forge.app import app


def test_gridviewspec_js_is_served() -> None:
    client = TestClient(app)
    for prefix in (GRID_STATIC_URL_PREFIX, LEGACY_GRID_STATIC_URL_PREFIX):
        resp = client.get(f"{prefix}/gridviewspec.min.js")
        assert resp.status_code == 200
        assert "javascript" in (resp.headers.get("content-type") or "")
        assert len(resp.content) > 1000
