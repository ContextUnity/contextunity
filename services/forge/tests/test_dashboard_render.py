"""Template-render regression tests for Forge dashboards (WS-3a).

The auth middleware short-circuits unauthenticated requests with 401, which
hides template-rendering errors. These tests mount the dashboard routes WITHOUT
the auth middleware so every template is actually rendered with its (stub)
context — catching Django-filter / missing-context regressions.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import TypeVar

import pytest
import pytest_asyncio
from httpx2 import ASGITransport, AsyncClient
from starlette.applications import Starlette

from contextunity.forge.dashboard.routes import routes

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.usefixtures("inline_dashboard_rendering"),
    pytest.mark.usefixtures("offline_dashboard_clients"),
]

_T = TypeVar("_T")

_PATHS = [
    "/",
    "/agents/",
    "/agents/1/",
    "/agents/hierarchy/",
    "/agents/hierarchy/t123/",
    "/memory/",
    "/traces/",
    "/traces/tr1/",
    "/api/chart-data/",
]


async def _run_inline(func: Callable[[], _T]) -> _T:
    return func()


@pytest.fixture
def inline_dashboard_rendering(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep render assertions independent from the runtime's thread executor."""
    monkeypatch.setattr(
        "contextunity.forge.dashboard.render.run_in_threadpool",
        _run_inline,
    )


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    # No auth middleware → handlers run and templates render.
    app = Starlette(routes=routes)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client


@pytest.mark.parametrize("path", _PATHS)
async def test_route_renders_without_server_error(client: AsyncClient, path: str) -> None:
    resp = await client.get(path)
    assert resp.status_code == 200, f"{path} → {resp.status_code} (template/handler error)"


@pytest.mark.parametrize(
    "path",
    [p for p in _PATHS if p != "/api/chart-data/"],
)
async def test_route_renders_grid_view_spec(client: AsyncClient, path: str) -> None:
    """HTML dashboard routes must embed a validated GridViewSpec render."""
    resp = await client.get(path)
    assert resp.status_code == 200
    assert "data-cm-grid-view-spec" in resp.text or "cm-grid-view-spec" in resp.text


async def test_index_renders_kpi_card_values(client: AsyncClient) -> None:
    """Overview KPI cards must SSR values (not title-only stubs)."""
    resp = await client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert "cm-card-value" in html
    assert "cm-card-label" in html
    assert "Tokens (24h)" in html
    assert 'id="forge-grid-page"' in html
    assert "cm-dashboard-page cm-page-table-layout" not in html


async def test_traces_page_renders_table_rows(client: AsyncClient) -> None:
    """Traces list must include SSR table rows when Brain returns data."""
    resp = await client.get("/traces/?range=all")
    assert resp.status_code == 200
    assert "traces_table" in resp.text
    assert "cm-page-table-layout" in resp.text
    if "cm-row" in resp.text:
        assert "tokens_display" in resp.text or "cm-card-value" not in resp.text


async def test_json_script_escapes_html_script_terminators() -> None:
    from contextunity.forge.dashboard.filters import json_script

    rendered = str(json_script(["</script><script>window.forge_xss=1</script>"], "payload"))

    assert "</script><script>" not in rendered
    assert "\\u003c/script\\u003e" in rendered
