"""English GridViewSpec chrome strings for Forge (no Django gettext)."""

from __future__ import annotations

# Subset of grid_view_spec locale/en + toolbar-only keys.
FORGE_GRID_I18N: dict[str, str] = {
    "tables.search": "Search…",
    "tables.records": "records",
    "tables.empty": "No data to display",
    "grid.loading": "Loading…",
    "grid.no_rows": "No records",
    "grid.records_label": "Records:",
    "multiselect.select": "Select",
    "multiselect.selected_count": "selected",
    "filter_bar.all": "All",
    "filter_bar.search": "Search",
    "filter_bar.apply": "Apply",
    "filter_bar.filters_label": "Filters",
    "search.smart_placeholder": "Smart search…",
    "search.clear": "Clear",
    "column_filter.placeholder": "Filter column…",
    "column_filter.sort": "Sort",
    "column_filter.open": "Column filter",
    "column_filter.clear": "Clear filter",
    "table.select_all": "Select all",
}


def forge_grid_translate(key: str) -> str:
    return FORGE_GRID_I18N.get(key, key)
