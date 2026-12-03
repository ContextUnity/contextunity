"""GridViewSpec static asset helpers for Starlette (no Django static tag)."""

from __future__ import annotations

from grid_view_spec.backends.starlette.static import GRID_STATIC_URL_PREFIX
from grid_view_spec.render.block_registry import blocks_require_charts
from grid_view_spec.types.spec import GridViewSpec

GRID_STATIC_PREFIX = GRID_STATIC_URL_PREFIX


def grid_asset_flags(spec: GridViewSpec) -> dict[str, bool]:
    """Return which optional grid-view bundles a spec needs."""
    return {
        "load_charts": blocks_require_charts(spec.blocks),
        "load_ag_grid": False,
    }


def grid_css_tags(*, load_ag_grid: bool = False) -> str:
    parts = [f'<link rel="stylesheet" href="{GRID_STATIC_PREFIX}/gridviewspec.min.css">']
    if load_ag_grid:
        parts.append(
            f'<link rel="stylesheet" href="{GRID_STATIC_PREFIX}/vendor/ag-grid-community.min.css">'
        )
    return "\n".join(parts)


def grid_js_tags(
    *,
    nonce: str,
    load_charts: bool = False,
    load_ag_grid: bool = False,
    preferences_url: str = "",
    i18n_catalog_json: str = "{}",
) -> str:
    parts = [
        (
            f'<script nonce="{nonce}">'
            "window.GridView=window.GridView||{};"
            f"GridView.preferencesUrl='{preferences_url}';"
            f"window.GridViewI18n={i18n_catalog_json};</script>"
        ),
        f'<script src="{GRID_STATIC_PREFIX}/gridviewspec.min.js"></script>',
    ]
    if load_charts:
        parts.append(
            '<script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>'
        )
        parts.append(f'<script src="{GRID_STATIC_PREFIX}/gridviewspec-charts.min.js"></script>')
    if load_ag_grid:
        parts.append(f'<script src="{GRID_STATIC_PREFIX}/gridviewspec-ag-grid.min.js"></script>')
    parts.append(
        f'<script nonce="{nonce}">'
        "if(window.GridView&&window.GridView.bootScope){GridView.bootScope(document);}</script>"
    )
    return "\n".join(parts)
