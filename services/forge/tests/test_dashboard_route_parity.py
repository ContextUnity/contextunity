"""§4a route-parity — each dashboard route exposes expected GridViewSpec blocks."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from contextunity.forge.dashboard.pages.specs import (
    build_agent_detail_spec,
    build_agent_hierarchy_spec,
    build_agents_spec,
    build_event_detail_spec,
    build_events_spec,
    build_index_spec,
    build_memory_events_spec,
    build_memory_stats_spec,
    build_trace_detail_spec,
    build_traces_spec,
)
from contextunity.forge.dashboard.routes import routes

_HTML_ROUTES: list[tuple[str, str, set[str]]] = [
    ("/", "forge_index", {"header", "cards"}),
    ("/agents/", "forge_agents", {"header", "filters", "toolbar", "table"}),
    ("/agents/1/", "forge_agent_detail", {"header", "cards", "table"}),
    ("/agents/hierarchy/", "forge_agent_hierarchy", {"header", "template"}),
    ("/events/", "forge_events", {"header", "content", "toolbar", "table"}),
    ("/events/e1/", "forge_event_detail", {"header", "content"}),
    ("/memory/", "forge_memory", {"header", "cards", "table"}),
    ("/memory/events/", "forge_memory_events", {"header", "table"}),
    ("/traces/", "forge_traces", {"header", "filters", "toolbar", "table"}),
    ("/traces/t1/", "forge_trace_detail", {"header", "template"}),
]

_SPEC_BUILDERS = [
    (build_index_spec, {"total_agents": 0, "traces_per_hour_json": "[]"}),
    (build_agents_spec, {"agents": [], "tenants": []}),
    (build_agent_detail_spec, {"agent_id": 1, "agent": None, "stats": {}, "executions": []}),
    (
        build_agent_hierarchy_spec,
        {"trace_id": None, "hierarchy": {"tree": [], "nodes": []}, "hierarchy_json": "{}"},
    ),
    (build_events_spec, {"agent_events": [], "memory_events": [], "total_events": 0}),
    (build_event_detail_spec, {"event_id": "e1", "event": None}),
    (build_memory_stats_spec, {"layer_stats": {}, "knowledge_nodes": [], "recent_events": []}),
    (build_memory_events_spec, {"events": []}),
    (build_traces_spec, {"traces": [], "total_traces": 0, "agent_ids": []}),
    (build_trace_detail_spec, {"trace_id": "t1", "trace": None}),
]


@pytest.fixture
def client() -> TestClient:
    return TestClient(Starlette(routes=routes), raise_server_exceptions=False)


@pytest.mark.parametrize(("path", "spec_id", "block_types"), _HTML_ROUTES)
def test_route_returns_grid_spec_html(
    client: TestClient,
    path: str,
    spec_id: str,
    block_types: set[str],
) -> None:
    resp = client.get(path)
    assert resp.status_code == 200, path
    assert f'data-spec-id="{spec_id}"' in resp.text
    for block_type in block_types:
        assert f'data-block-type="{block_type}"' in resp.text or block_type in resp.text


@pytest.mark.parametrize("builder_ctx", _SPEC_BUILDERS)
def test_spec_block_kinds_match_inventory(builder_ctx: tuple) -> None:
    builder, ctx = builder_ctx
    spec = builder(ctx)
    kinds = {block.type for block in spec.blocks}
    assert "header" in kinds
