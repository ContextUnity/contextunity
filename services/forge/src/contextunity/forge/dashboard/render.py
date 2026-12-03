"""Render Forge dashboard pages through grid-view-spec."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial
from typing import TypedDict

from grid_view_spec.backends.jinja2.renderer import render_html
from grid_view_spec.i18n import get_js_i18n_catalog_json
from grid_view_spec.types.json import RowDict
from grid_view_spec.types.spec import GridViewSpec
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.templating import Jinja2Templates

from contextunity.forge.auth.web_security import csp_nonce
from contextunity.forge.dashboard.assets import grid_asset_flags, grid_css_tags, grid_js_tags
from contextunity.forge.dashboard.host import ForgeGridViewHost
from contextunity.forge.dashboard.jinja_env import dashboard_templates, make_jinja_env

_templates: Jinja2Templates = dashboard_templates()
_jinja_env = make_jinja_env()


class _GridShellContext(TypedDict):
    request: Request
    page_title: str
    active_nav: str
    page_layout: str
    grid_html: str
    grid_css: str
    grid_js: str


async def render_dashboard_page(
    request: Request,
    spec: GridViewSpec,
    rows: Sequence[RowDict],
    *,
    page_title: str,
    active_nav: str,
    page_layout: str = "dashboard",
) -> Response:
    """Build a base-wrapped HTML page from a GridViewSpec."""
    host = ForgeGridViewHost(request, jinja_env=_jinja_env)
    grid_html = await run_in_threadpool(partial(render_html, spec, rows, host=host))
    flags = grid_asset_flags(spec)
    context: _GridShellContext = {
        "request": request,
        "page_title": page_title,
        "active_nav": active_nav,
        "page_layout": page_layout,
        "grid_html": grid_html,
        "grid_css": grid_css_tags(load_ag_grid=flags["load_ag_grid"]),
        "grid_js": grid_js_tags(
            nonce=csp_nonce(request),
            load_charts=flags["load_charts"],
            load_ag_grid=flags["load_ag_grid"],
            preferences_url=host.url_for("grid_prefs"),
            i18n_catalog_json=get_js_i18n_catalog_json(host),
        ),
    }
    return _templates.TemplateResponse(
        request,
        "dashboard/_grid_shell.html",
        dict(context),
    )


__all__ = ["render_dashboard_page"]
