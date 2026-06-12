"""GridViewSpec validation for Forge dashboard pages (WS-4)."""

from __future__ import annotations

import pytest
from grid_view_spec.types.result import GridViewPolicy
from grid_view_spec.validate.validate import validate_spec
from grid_view_spec.validate.wire import spec_to_wire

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

_POLICY = GridViewPolicy(allow_template_file=True)


def _assert_valid(spec: object, *, label: str) -> None:
    result = validate_spec(spec, policy=_POLICY)
    assert result.ok, f"{label}: {result.diagnostics}"
    wire = spec_to_wire(spec)
    assert isinstance(wire, dict)
    assert wire.get("id")


@pytest.mark.parametrize(
    ("builder", "ctx", "label"),
    [
        (build_index_spec, {"total_agents": 1, "traces_per_hour_json": "[]"}, "index"),
        (build_agents_spec, {"agents": [], "tenants": []}, "agents"),
        (
            build_agent_detail_spec,
            {"agent_id": 1, "agent": None, "stats": {}, "executions": []},
            "agent_detail",
        ),
        (build_traces_spec, {"traces": [], "total_traces": 0, "agent_ids": []}, "traces"),
        (build_events_spec, {"agent_events": [], "memory_events": [], "total_events": 0}, "events"),
        (build_event_detail_spec, {"event_id": "e1", "event": None}, "event_detail"),
        (
            build_memory_stats_spec,
            {"layer_stats": {}, "knowledge_nodes": [], "recent_events": []},
            "memory",
        ),
        (build_memory_events_spec, {"events": []}, "memory_events"),
        (build_trace_detail_spec, {"trace_id": "t1", "trace": None}, "trace_detail"),
        (
            build_agent_hierarchy_spec,
            {"trace_id": None, "hierarchy": {"tree": [], "nodes": []}, "hierarchy_json": "{}"},
            "agent_hierarchy",
        ),
    ],
)
def test_dashboard_spec_validates(builder, ctx: dict, label: str) -> None:
    _assert_valid(builder(ctx), label=label)


def test_trace_detail_spec_has_template_block() -> None:
    spec = build_trace_detail_spec({"trace_id": "abc", "trace": None})
    block_types = {block.type for block in spec.blocks}
    assert "template" in block_types
    assert "header" in block_types


def test_traces_spec_has_table_and_filters() -> None:
    spec = build_traces_spec({"traces": [], "total_traces": 0, "agent_ids": []})
    block_types = {block.type for block in spec.blocks}
    assert "table" in block_types
    assert "filters" in block_types
    assert "toolbar" in block_types
