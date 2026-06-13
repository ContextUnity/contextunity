"""Template-render regression tests for Forge dashboards (WS-3a).

The auth middleware short-circuits unauthenticated requests with 401, which
hides template-rendering errors. These tests mount the dashboard routes WITHOUT
the auth middleware so every template is actually rendered with its (stub)
context — catching Django-filter / missing-context regressions.
"""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from contextunity.forge.dashboard.routes import routes

_PATHS = [
    "/",
    "/agents/",
    "/agents/1/",
    "/agents/hierarchy/",
    "/agents/hierarchy/t123/",
    "/events/",
    "/events/e1/",
    "/memory/",
    "/memory/events/",
    "/traces/",
    "/traces/tr1/",
    "/api/chart-data/",
]


@pytest.fixture
def client() -> TestClient:
    # No auth middleware → handlers run and templates render.
    app = Starlette(routes=routes)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("path", _PATHS)
def test_route_renders_without_server_error(client: TestClient, path: str) -> None:
    resp = client.get(path)
    assert resp.status_code == 200, f"{path} → {resp.status_code} (template/handler error)"


@pytest.mark.parametrize(
    "path",
    [p for p in _PATHS if p != "/api/chart-data/"],
)
def test_route_renders_grid_view_spec(client: TestClient, path: str) -> None:
    """HTML dashboard routes must embed a validated GridViewSpec render."""
    resp = client.get(path)
    assert resp.status_code == 200
    assert "data-cm-grid-view-spec" in resp.text or "cm-grid-view-spec" in resp.text


def test_index_renders_kpi_card_values(client: TestClient) -> None:
    """Overview KPI cards must SSR values (not title-only stubs)."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert "cm-card-value" in html
    assert "cm-card-label" in html
    assert "Tokens (24h)" in html
    assert 'id="forge-grid-page"' in html
    assert "cm-dashboard-page cm-page-table-layout" not in html


def test_traces_page_renders_table_rows(client: TestClient) -> None:
    """Traces list must include SSR table rows when Brain returns data."""
    resp = client.get("/traces/?range=all")
    assert resp.status_code == 200
    assert "traces_table" in resp.text
    assert "cm-page-table-layout" in resp.text
    if "cm-row" in resp.text:
        assert "tokens_display" in resp.text or "cm-card-value" not in resp.text
