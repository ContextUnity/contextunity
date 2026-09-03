"""Forge agents faceting: row-core exclude-own + counted toolbar options."""

from __future__ import annotations

from grid_view_spec.types.filters_v2 import GridViewFilters
from grid_view_spec.types.json import JsonObject

from contextunity.forge.dashboard.context_types import AgentsListContext
from contextunity.forge.dashboard.pages.specs import build_agents_spec, filter_agent_rows


def _rows() -> list[JsonObject]:
    def row(rid: str, tenant: str, status: str) -> JsonObject:
        return {
            "id": rid,
            "agent_name": rid.upper(),
            "tenant_id": tenant,
            "status": status,
            "request_count": 1,
            "error_count": 0,
            "success_pct": 100,
        }

    return [row("a", "t1", "active"), row("b", "t1", "inactive"), row("c", "t2", "active")]


def test_filter_agent_rows_exclude_own() -> None:
    rows = _rows()
    assert len(filter_agent_rows(rows, status="active")) == 2
    # exclude-own: counting the status facet ignores the status selection
    assert len(filter_agent_rows(rows, status="active", exclude="status")) == 3
    assert len(filter_agent_rows(rows, tenant="t1")) == 2


def test_build_agents_spec_facet_counts() -> None:
    ctx = AgentsListContext(
        active_nav="agents",
        agents=[],
        tenants=["t1", "t2"],
        tenant_filter="",
        status_filter="active",
    )
    spec = build_agents_spec(ctx, rows=_rows())
    filters = next(b for b in spec.blocks if isinstance(b, GridViewFilters))
    assert filters.facets is True
    tenant_f = next(f for f in filters.schema if f.param == "tenant")
    counts = {o.value: o.count for o in tenant_f.options}
    # status=active applied to the tenant facet (exclude-own): t1→1 active, t2→1 active
    assert counts.get("t1") == 1
    assert counts.get("t2") == 1
    status_f = next(f for f in filters.schema if f.param == "status")
    status_counts = {o.value: o.count for o in status_f.options}
    # status facet ignores its own selection: active=2, inactive=1
    assert status_counts.get("active") == 2
    assert status_counts.get("inactive") == 1
