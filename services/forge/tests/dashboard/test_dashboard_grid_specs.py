"""GridViewSpec validation for Forge dashboard pages (WS-4)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from grid_view_spec.types.content import GridViewTemplate
from grid_view_spec.types.result import GridViewPolicy
from grid_view_spec.types.spec import GridViewSpec
from grid_view_spec.validate.validate import validate_spec
from grid_view_spec.validate.wire import spec_to_wire

from contextunity.forge.dashboard.context_types import (
    AgentDetailContext,
    AgentHierarchyContext,
    AgentsListContext,
    IndexContext,
    MemoryStatsContext,
    TraceDetailContext,
    TracesSearchContext,
)
from contextunity.forge.dashboard.pages.hierarchy import build_agent_hierarchy
from contextunity.forge.dashboard.pages.specs import (
    build_agent_detail_spec,
    build_agent_hierarchy_spec,
    build_agents_spec,
    build_index_spec,
    build_memory_stats_spec,
    build_trace_detail_spec,
    build_traces_spec,
)

_POLICY = GridViewPolicy(allow_template_file=True)
DashboardSpecBuilder = Callable[[], GridViewSpec]


def _assert_valid(spec: GridViewSpec, *, label: str) -> None:
    result = validate_spec(spec, policy=_POLICY)
    assert result.ok, f"{label}: {result.diagnostics}"
    wire = spec_to_wire(spec)
    assert isinstance(wire, dict)
    assert wire.get("id")


@pytest.mark.parametrize(
    ("builder", "label"),
    [
        (
            lambda: build_index_spec(
                IndexContext(
                    title="",
                    active_nav="",
                    is_local_mode=False,
                    tenant_id="",
                    total_agents=1,
                    active_agents=0,
                    total_traces=0,
                    traces_24h=0,
                    traces_1h=0,
                    total_conversation_records=0,
                    total_cells=0,
                    tokens_24h_total=0,
                    total_tokens=0,
                    avg_timing_ms=0,
                    p95_timing_ms=0,
                    total_cost="0.0000",
                    cost_24h_total="0.0000",
                    unique_sessions=0,
                    unique_users=0,
                    security_event_count=0,
                    traces_per_hour_json="[]",
                    trace_by_agent={},
                    tool_usage={},
                    knowledge_by_kind={},
                    services_state={},
                    trace_by_graph={},
                )
            ),
            "index",
        ),
        (
            lambda: build_agents_spec(
                AgentsListContext(
                    active_nav="",
                    agents=[],
                    tenants=[],
                    tenant_filter="",
                    status_filter="",
                )
            ),
            "agents",
        ),
        (
            lambda: build_agent_detail_spec(
                AgentDetailContext(
                    active_nav="",
                    agent_id="1",
                    agent=None,
                    stats={
                        "total": 0,
                        "completed": 0,
                        "failed": 0,
                        "total_tokens": 0,
                        "avg_duration_ms": 0,
                    },
                    executions=[],
                )
            ),
            "agent_detail",
        ),
        (
            lambda: build_traces_spec(
                TracesSearchContext(
                    active_nav="",
                    traces=[],
                    total_traces=0,
                    agent_ids=[],
                    agent_id="",
                    tenant_ids=[],
                    tenant_id="",
                    graph_names=[],
                    graph_name="",
                    user_ids=[],
                    user_id="",
                    session_id="",
                    service="",
                    time_range="30d",
                    page=1,
                    previous_page_url="",
                    next_page_url="/traces/?page=2",
                )
            ),
            "traces",
        ),
        (
            lambda: build_memory_stats_spec(
                MemoryStatsContext(
                    active_nav="",
                    tenant_id="",
                    layer="",
                    time_range="",
                    layer_stats={},
                    cells=[],
                    knowledge_stats={},
                )
            ),
            "memory",
        ),
        (
            lambda: build_trace_detail_spec(
                TraceDetailContext(
                    active_nav="",
                    trace_id="t1",
                    trace=None,
                    cost_usd=0.0,
                    session_traces=[],
                    journey_steps=[],
                    related_conversation_records=[],
                    related_cells=[],
                    redis_state={},
                    graph_info_json="{}",
                    messages_flow_json="{}",
                )
            ),
            "trace_detail",
        ),
        (
            lambda: build_agent_hierarchy_spec(
                AgentHierarchyContext(
                    active_nav="",
                    trace_id=None,
                    tenant_id="",
                    total_events=0,
                    hierarchy=build_agent_hierarchy([]),
                )
            ),
            "agent_hierarchy",
        ),
    ],
)
def test_dashboard_spec_validates(builder: DashboardSpecBuilder, label: str) -> None:
    _assert_valid(builder(), label=label)


def test_traces_spec_has_typed_pagination_template() -> None:
    spec = build_traces_spec(
        TracesSearchContext(
            active_nav="traces",
            traces=[],
            total_traces=401,
            agent_ids=[],
            agent_id="",
            tenant_ids=[],
            tenant_id="acme",
            graph_names=[],
            graph_name="",
            user_ids=[],
            user_id="",
            session_id="",
            service="",
            time_range="30d",
            page=2,
            previous_page_url="/traces/?tenant_id=acme&page=1",
            next_page_url="/traces/?tenant_id=acme&page=3",
        )
    )

    pagination = next(block for block in spec.blocks if block.id == "traces_pagination")

    assert isinstance(pagination, GridViewTemplate)
    assert pagination.template == "dashboard/grid_templates/traces_pagination.html"
    assert pagination.context["page"] == 2
    assert pagination.context["next_page_url"] == "/traces/?tenant_id=acme&page=3"
