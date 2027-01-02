"""Render Forge dashboard pages through grid-view-spec."""

from __future__ import annotations

from collections.abc import Sequence

from grid_view_spec.backends.starlette import GridView
from grid_view_spec.types.host import GridViewHostConfig
from grid_view_spec.types.json import RowDict
from grid_view_spec.types.spec import GridViewSpec
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response

from contextunity.forge.auth.web_security import ECHARTS_SCRIPT_URL, pin_script_integrity
from contextunity.forge.dashboard.grid_i18n import forge_grid_translate
from contextunity.forge.dashboard.host import DefaultPrefs, current_subject_id
from contextunity.forge.dashboard.jinja_env import dashboard_templates

_GRID_CONFIG = GridViewHostConfig(echarts_cdn_url=ECHARTS_SCRIPT_URL)


def install_grid_view(app: Starlette) -> None:
    """Give ``app`` the GridViewSpec pages, bundles, and saved views of the operator.

    Without a guard the package refuses its data routes; Forge registers no export or lazy block.
    """
    app.state.grid_view = GridView(
        app,
        prefix="/grid",
        config=_GRID_CONFIG,
        jinja_env=dashboard_templates().env,
        translate=lambda _request, key: forge_grid_translate(key),
        preferences=DefaultPrefs(),
        current_user=current_subject_id,
    )


async def render_dashboard_page(
    request: Request,
    spec: GridViewSpec,
    rows: Sequence[RowDict],
    *,
    page_title: str,
    active_nav: str,
    page_layout: str = "dashboard",
) -> Response:
    """Build a base-wrapped HTML page from a GridViewSpec; it renders off the event loop."""
    grid: object = request.app.state.grid_view
    if not isinstance(grid, GridView):
        raise RuntimeError("install_grid_view was not called for this application")
    page = grid.page(
        request,
        spec=spec,
        rows=rows,
        title=page_title,
        template="dashboard/_grid_shell.html",
        context={"page_title": page_title, "active_nav": active_nav, "page_layout": page_layout},
    )
    encode = page.render

    def render_pinned(content: str) -> bytes | memoryview[int]:
        return encode(pin_script_integrity(content))

    # The package renders while it sends; this is the one step that sees the whole document.
    page.render = render_pinned
    return page


__all__ = ["install_grid_view", "render_dashboard_page"]
