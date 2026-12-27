"""Direct renderer and host contracts for Forge GridViewSpec dashboards."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Generator
from html import unescape
from pathlib import Path

import pytest
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from contextunity.core.tokens import ContextToken
from grid_view_spec.types.blocks import GridViewBlock
from grid_view_spec.types.content import GridViewChart, GridViewCharts, GridViewTemplate
from grid_view_spec.types.header import GridViewHeader
from grid_view_spec.types.json import RowDict
from grid_view_spec.types.layout import GridViewArea, GridViewLayout
from grid_view_spec.types.spec import GridViewSpec
from grid_view_spec.types.table_v2 import GridViewColumn, GridViewTable
from grid_view_spec.types.toolbar import GridViewSearch, GridViewToolbar
from jinja2 import TemplateNotFound
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.testclient import TestClient
from support.forge_csrf import login_csrf_token

from contextunity.forge.app import create_app
from contextunity.forge.config import ForgeConfig, reset_config, set_config
from contextunity.forge.dashboard.host import (
    SqlitePrefs,
    close_default_sqlite_prefs,
    current_subject_id,
)
from contextunity.forge.dashboard.render import render_dashboard_page

_TEST_SECRET = "test-platform-secret-for-dashboard-grid-rendering"


@pytest.fixture
def configured_dashboard(tmp_path: Path) -> Generator[None, None, None]:
    reset_core_config()
    reset_config()
    close_default_sqlite_prefs()
    set_config(
        ForgeConfig(
            host="127.0.0.1",
            local_mode=True,
            data_dir=str(tmp_path),
            security=SharedSecurityConfig(platform_secret=_TEST_SECRET),
        )
    )
    reset_signing_backend()
    yield
    close_default_sqlite_prefs()
    reset_core_config()
    reset_config()
    reset_signing_backend()


def _spec(*blocks: GridViewBlock) -> GridViewSpec:
    root = GridViewArea(id="root", type="stack", blocks=tuple(block.id for block in blocks))
    return GridViewSpec(id="forge_render_test", blocks=blocks, layout=GridViewLayout(root=root))


def _serve(spec: GridViewSpec, rows: tuple[RowDict, ...] = ()) -> TestClient:
    """Return an operator's client of the production app with ``spec`` at ``/live-grid/``."""

    async def page(request: Request) -> Response:
        return await render_dashboard_page(
            request, spec, rows, page_title="Live grid", active_nav="index"
        )

    app = create_app()
    app.router.routes.append(Route("/live-grid/", page))
    bearer, _, _ = mint_local_operator_token(platform_secret=_TEST_SECRET)
    return TestClient(
        app, base_url="https://testserver", headers={"Authorization": f"Bearer {bearer}"}
    )


def _page_config(html: str) -> dict[str, object]:
    """Return the JSON that the package gives to its browser runtime."""
    config = re.search(r'<script[^>]*id="grid-view-config"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert config is not None
    return dict(json.loads(config[1]))


def test_page_loads_its_bundles_under_the_content_security_policy(
    configured_dashboard: None,
) -> None:
    spec = _spec(
        GridViewHeader(id="render_header", title="Live grid", presentation="plain"),
        GridViewTable(
            id="render_table",
            backend="simple",
            columns=(GridViewColumn(id="label", label="Label", field="label"),),
        ),
        GridViewCharts(
            id="render_charts",
            charts=(GridViewChart(id="bars", x="x", y=("y",), data=({"x": "a", "y": 1},)),),
        ),
    )
    client = _serve(spec, ({"label": "Rendered row"},))
    response = client.get("/live-grid/")

    assert response.status_code == 200
    assert 'id="cm-table-render_table"' in response.text
    assert "Rendered row" in response.text
    script_src = response.headers["content-security-policy"].partition("script-src ")[2]
    allowed = script_src.partition(";")[0].split()
    scripts = re.findall(r'<script[^>]*\ssrc="([^"]+)"', response.text)
    external = [url for url in scripts if not url.startswith("/")]
    assert any("echarts" in url for url in external)
    assert set(external) <= set(allowed)
    # The runtime loads the charts of a later swap itself, where no nonce applies.
    assert _page_config(response.text)["chartsCdn"] in allowed

    own = [url for url in scripts if url.startswith("/") and "/cu-theme/" not in url]
    own += re.findall(r'<link rel="stylesheet" href="(/(?!static/cu-theme/)[^"]+)"', response.text)
    assert {url.partition("?")[0].rpartition("/")[2] for url in own} == {
        "gridviewspec.min.js",
        "gridviewspec-charts.min.js",
        "gridviewspec.min.css",
    }
    for url in own:
        assert client.get(url).status_code == 200, url
        assert TestClient(client.app).get(url, follow_redirects=False).status_code == 302, url


def test_search_saved_from_a_page_is_on_the_next_page(configured_dashboard: None) -> None:
    client = _serve(
        _spec(
            GridViewToolbar(id="bar", search=GridViewSearch(param="q", bind="grid")),
            GridViewTable(
                id="grid",
                backend="simple",
                columns=(GridViewColumn(id="label", label="Label", field="label"),),
                settings=("modal",),
            ),
        )
    )
    csrf = login_csrf_token(client)
    preferences_url = _page_config(client.get("/live-grid/").text)["preferencesUrl"]
    assert isinstance(preferences_url, str)
    saved = client.post(
        preferences_url,
        json={
            "grid_id": "grid",
            "searches": ["status:failed"],
            "colPresets": {"Wide": [{"colId": "label", "width": 300}]},
        },
        headers={"X-CSRFToken": csrf},
        follow_redirects=False,
    )

    assert saved.status_code == 200
    page = unescape(client.get("/live-grid/").text)
    assert """data-cm-saved-searches='["status:failed"]'""" in page
    assert '"Wide":[{"colId":"label","width":300}]' in page


@pytest.mark.parametrize(
    ("user_id", "expected_subject"),
    [("operator-42", "operator-42"), (None, "token-42")],
)
def test_saved_views_belong_to_the_user_or_else_to_the_token(
    user_id: str | None, expected_subject: str
) -> None:
    request = Request({"type": "http"})
    assert current_subject_id(request) is None
    request.state.forge_token = ContextToken(token_id="token-42", permissions=(), user_id=user_id)
    assert current_subject_id(request) == expected_subject


def test_sqlite_prefs_recovers_defaults_from_corrupt_stored_json(tmp_path: Path) -> None:
    db_path = tmp_path / "grid_prefs.sqlite"
    prefs = SqlitePrefs(db_path)
    try:
        with sqlite3.connect(db_path) as connection:
            connection.execute(
                (
                    "INSERT INTO grid_prefs (subject_id, grid_id, col_presets, searches) "
                    "VALUES (?, ?, ?, ?)"
                ),
                ("subject-1", "forge_agents", "{", "["),
            )

        recovered = prefs.get("subject-1", "forge_agents")

        assert recovered.col_presets == {}
        assert recovered.searches == ()
    finally:
        prefs.close()


def test_renderer_propagates_real_host_template_error(
    configured_dashboard: None,
) -> None:
    name = "dashboard/grid_templates/not-present.html"
    client = _serve(_spec(GridViewTemplate(id="missing_template", mode="file", template=name)))
    with pytest.raises(TemplateNotFound, match=name):
        client.get("/live-grid/")
