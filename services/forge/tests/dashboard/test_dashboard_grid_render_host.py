"""Direct renderer and host contracts for Forge GridViewSpec dashboards."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.core.tokens import ContextToken
from grid_view_spec.backends.starlette.static import GRID_STATIC_URL_PREFIX
from grid_view_spec.types.content import GridViewTemplate
from grid_view_spec.types.header import GridViewHeader
from grid_view_spec.types.json import RowDict
from grid_view_spec.types.layout import GridViewArea, GridViewLayout
from grid_view_spec.types.spec import GridViewSpec
from grid_view_spec.types.table_v2 import GridViewColumn, GridViewTable
from jinja2 import TemplateNotFound
from starlette.requests import Request
from starlette.types import Scope

from contextunity.forge.app import app as forge_app
from contextunity.forge.config import ForgeConfig, reset_config, set_config
from contextunity.forge.dashboard import render as dashboard_render
from contextunity.forge.dashboard.host import (
    ForgeGridViewHost,
    SqlitePrefs,
    close_default_sqlite_prefs,
)
from contextunity.forge.dashboard.jinja_env import make_jinja_env


@pytest.fixture
def configured_dashboard_store(tmp_path: Path) -> Generator[None, None, None]:
    reset_config()
    close_default_sqlite_prefs()
    set_config(ForgeConfig(host="127.0.0.1", local_mode=True, data_dir=str(tmp_path)))
    yield
    close_default_sqlite_prefs()
    reset_config()


def _request() -> Request:
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "app": forge_app,
        "router": forge_app.router,
        "state": {"csp_nonce": "test-nonce"},
    }
    return Request(scope)


def _minimal_table_spec() -> GridViewSpec:
    header = GridViewHeader(id="render_header", title="Live grid", presentation="plain")
    table = GridViewTable(
        id="render_table",
        backend="simple",
        columns=(GridViewColumn(id="label", label="Label", field="label"),),
        empty_message="No rows.",
    )
    return GridViewSpec(
        id="forge_render_test",
        blocks=(header, table),
        layout=GridViewLayout(
            root=GridViewArea(id="root", type="stack", blocks=(header.id, table.id)),
        ),
    )


def _missing_template_spec() -> GridViewSpec:
    template = GridViewTemplate(
        id="missing_template",
        mode="file",
        template="dashboard/grid_templates/not-present.html",
    )
    return GridViewSpec(
        id="forge_missing_template",
        blocks=(template,),
        layout=GridViewLayout(root=GridViewArea(id="root", type="stack", blocks=(template.id,))),
    )


def test_renderer_composes_grid_assets_and_preferences_url(
    configured_dashboard_store: None,
) -> None:
    rows: tuple[RowDict, ...] = ({"label": "Rendered row"},)

    response = asyncio.run(
        dashboard_render.render_dashboard_page(
            _request(),
            _minimal_table_spec(),
            rows,
            page_title="Live grid",
            active_nav="index",
        )
    )

    body = bytes(response.body).decode()
    assert f"{GRID_STATIC_URL_PREFIX}/gridviewspec.min.css" in body
    assert f"{GRID_STATIC_URL_PREFIX}/gridviewspec.min.js" in body
    assert "GridView.preferencesUrl='http://testserver/grid/preferences/';" in body
    assert '<script nonce="test-nonce">window.GridView=' in body
    assert 'id="cm-table-render_table"' in body
    assert "Rendered row" in body


@pytest.mark.parametrize(
    ("user_id", "expected_subject"),
    [("operator-42", "operator-42"), (None, "token-42")],
)
def test_host_subject_uses_user_id_then_token_id_fallback(
    tmp_path: Path,
    user_id: str | None,
    expected_subject: str,
) -> None:
    request = _request()
    request.state.forge_token = ContextToken(token_id="token-42", permissions=(), user_id=user_id)
    prefs = SqlitePrefs(tmp_path / "grid_prefs.sqlite")
    try:
        host = ForgeGridViewHost(request, prefs=prefs)
        assert host.current_subject_id() == expected_subject
    finally:
        prefs.close()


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


def test_host_reports_jinja_template_availability(
    tmp_path: Path,
) -> None:
    prefs = SqlitePrefs(tmp_path / "grid_prefs.sqlite")
    try:
        host = ForgeGridViewHost(_request(), prefs=prefs, jinja_env=make_jinja_env())
        assert host.template_exists("dashboard/grid_templates/agent_hierarchy_body.html")
        assert not host.template_exists("dashboard/grid_templates/not-present.html")
    finally:
        prefs.close()


def test_renderer_propagates_real_host_template_error(
    configured_dashboard_store: None,
) -> None:
    with pytest.raises(TemplateNotFound, match="dashboard/grid_templates/not-present.html"):
        asyncio.run(
            dashboard_render.render_dashboard_page(
                _request(),
                _missing_template_spec(),
                (),
                page_title="Missing template",
                active_nav="index",
            )
        )
