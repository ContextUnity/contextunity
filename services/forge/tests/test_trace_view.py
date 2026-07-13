"""Tests for trace_view.build_trace_detail_context and builders.trace_detail_context."""

from __future__ import annotations

import json

from contextunity.forge.dashboard.pages.builders import trace_detail_context
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_trace() -> dict:
    """Build a realistic trace dict mimicking admin_get_trace_details output."""
    return {
        "id": "trace-abc-123",
        "agent_id": "router:dispatcher",
        "graph_name": "g:main",
        "timing_ms": 42000,
        "token_usage": {
            "input_tokens": 1000,
            "output_tokens": 500,
        },
        "tool_calls": [
            {"tool": "sql_query", "args": {"query": "SELECT 1"}},
        ],
        "security_flags": {
            "shield_enabled": False,
            "shield_mode": "passthrough",
            "pii_masking_enabled": False,
        },
        "provenance": [
            "prompt:llm_x:v3",
            "pii:masked",
        ],
        "metadata": {
            "model_key": "anthropic/claude-4.5-sonnet",
            "langfuse_trace_url": "http://lf/x",
            "iterations": 2,
            "message_count": 4,
            "steps": [
                {
                    "is_group": True,
                    "node": "invoke_llm",
                    "children": [
                        {
                            "type": "tool_call",
                            "tool": "sql_query",
                            "args_json": '{"query": "SELECT 1"}',
                            "result_json": '{"rows": []}',
                            "has_result": True,
                            "tokens_in": 300,
                            "tokens_out": 100,
                        },
                        {
                            "type": "assistant",
                            "tool": "llm_x",
                            "args_json": '"Done."',
                            "tokens_in": 700,
                            "tokens_out": 400,
                        },
                    ],
                }
            ],
        },
    }


class FakeClient:
    """Minimal fake BrainAdminClient that returns a fixed trace dict."""

    def __init__(self, trace: dict) -> None:
        self._trace = trace

    async def admin_get_trace_details(self, trace_id: str) -> dict:
        return self._trace

    async def get_related_episodes(self, trace_id: str) -> list[dict]:
        return []

    async def get_session_traces(self, session_id: str, **_: object) -> list[dict]:
        return []

    async def get_cells(self, **_: object) -> list[dict]:
        return []

    async def close(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Sync tests against build_trace_detail_context
# ---------------------------------------------------------------------------


def test_session_traces_enriched_with_short_id_and_current() -> None:
    trace = _make_trace()
    session = [
        {"id": "trace-abc-123", "timing_ms": 100, "created_at": "2026-01-01T00:00:00"},
        {"id": "other-trace-id", "timing_ms": 200, "created_at": "2026-01-01T00:01:00"},
    ]
    ctx = build_trace_detail_context(trace, "trace-abc-123", session_traces=session)
    rows = ctx["session_traces"]
    assert rows[0]["short_id"] == "trace-abc-12…"
    assert rows[0]["is_current"] is True
    assert rows[1]["is_current"] is False


def test_trace_detail_template_renders_graph_journey() -> None:
    from contextunity.forge.dashboard.jinja_env import make_jinja_env
    from contextunity.forge.dashboard.json_convert import to_json_object

    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    template_ctx = to_json_object({k: v for k, v in ctx.items() if k not in {"active_nav"}})

    class _Req:
        def url_for(self, name: str, **kwargs: object) -> str:
            if kwargs:
                return f"/{name}/{kwargs.get('trace_id', '')}"
            return f"/{name}/"

    env = make_jinja_env()
    tpl = env.get_template("dashboard/grid_templates/trace_detail_body.html")
    html = tpl.render(request=_Req(), **template_ctx)
    assert "Graph Journey" in html
    assert "cu-timeline" in html
    assert "CONTEXTTOKEN" in html


def test_cost_usd_positive() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["cost_usd"] > 0, f"expected positive cost, got {ctx['cost_usd']}"


def test_duration_class_rose_for_42s() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-rose", (
        f"expected cu-badge-rose for 42000ms, got {ctx['trace']['duration_class']}"
    )


def test_pii_masking_enabled_from_provenance() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["pii_masking_enabled"] is True


def test_agent_display_and_service() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["agent_service"] == "router"
    assert ctx["trace"]["agent_display"] == "Dispatcher"


def test_messages_flow_json_non_empty_and_has_assistant() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    flow = json.loads(ctx["messages_flow_json"])
    assert isinstance(flow, list)
    assert len(flow) >= 2
    roles = [m.get("role") for m in flow]
    assert "assistant" in roles, f"No assistant message found; roles={roles}"


def test_graph_info_json_structure() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    info = json.loads(ctx["graph_info_json"])
    assert isinstance(info, dict)
    assert "name" in info
    assert "tokens_total" in info
    assert "graph_flow" in info


def test_none_trace_returns_empty_shell() -> None:
    ctx = build_trace_detail_context(None, "x")
    assert ctx["messages_flow_json"] == "[]"
    assert ctx["graph_info_json"] == "{}"
    assert ctx["cost_usd"] == 0.0
    assert ctx["trace"] is None


def test_episode_enrichment() -> None:
    trace = _make_trace()
    episodes = [
        {
            "id": "ep1",
            "metadata": {
                "tool_calls": [{"tool": "sql"}],
            },
        }
    ]
    ctx = build_trace_detail_context(trace, "trace-abc-123", related_episodes=episodes)
    enriched = ctx["related_episodes"]
    assert len(enriched) == 1
    ep = enriched[0]
    assert "sql" in ep["tool_names"], f"expected 'sql' in tool_names, got {ep['tool_names']!r}"
    assert ep["event_type"] == "episode"


def test_duration_class_amber() -> None:
    trace = _make_trace()
    trace["timing_ms"] = 15000
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-amber"


def test_duration_class_slate() -> None:
    trace = _make_trace()
    trace["timing_ms"] = 5000
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-slate"


def test_duration_class_emerald() -> None:
    trace = _make_trace()
    trace["timing_ms"] = 1000
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-emerald"


def test_langfuse_url_extracted() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["langfuse_url"] == "http://lf/x"


def test_raw_metadata_keeps_view_detail_contract() -> None:
    trace = _make_trace()
    trace["metadata"]["project_config"] = {"graph": {"planner": {"nodes": ["planner"]}}}
    trace["metadata"]["tenant_id"] = "sample_project"

    ctx = build_trace_detail_context(trace, "trace-abc-123")
    raw = ctx["trace"]["raw_metadata"]

    assert raw["project_config"] == {"graph": {"planner": {"nodes": ["planner"]}}}
    assert raw["tenant_id"] == "sample_project"
    assert "steps" not in raw
    assert "model_key" not in raw


# ---------------------------------------------------------------------------
# Async test: builders.trace_detail_context with FakeClient
# ---------------------------------------------------------------------------


async def test_builders_trace_detail_with_fake_client() -> None:
    trace = _make_trace()
    fake = FakeClient(trace)

    ctx = await trace_detail_context("trace-abc-123", client=fake)

    # active_nav must be "traces"
    assert ctx["active_nav"] == "traces"
    # trace must be enriched (has duration_class)
    assert "duration_class" in ctx["trace"], "trace not enriched — duration_class missing"
    # cost must be computed
    assert ctx["cost_usd"] > 0
