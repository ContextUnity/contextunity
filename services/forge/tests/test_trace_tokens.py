"""Tests for trace token resolution from metadata.steps."""

from __future__ import annotations

from contextunity.core.narrowing import as_int

from contextunity.forge.dashboard.pages.builders import _enrich_trace_for_display
from contextunity.forge.dashboard.pages.tokens import (
    apply_resolved_tokens_to_trace,
    resolve_trace_token_totals,
)
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context


def test_resolve_tokens_from_group_cumulative() -> None:
    trace = {
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_cost": 0.001},
        "metadata": {
            "model_key": "gpt-5-mini",
            "steps": [
                {
                    "is_group": True,
                    "cumulative_tokens": 1734,
                    "children": [{"tokens_in": 0, "tokens_out": 0}],
                },
                {"is_group": True, "cumulative_tokens": 350, "children": []},
            ],
        },
    }
    inp, out, total = resolve_trace_token_totals(trace)
    assert total == 2084
    assert inp == 0 and out == 0

    apply_resolved_tokens_to_trace(trace)
    assert trace["tokens_display"] == "2,084"
    assert trace["token_usage"]["total_tokens"] == 2084


def test_enrich_trace_for_display_sets_tokens_display() -> None:
    trace = {
        "id": "t1",
        "agent_id": "sample_project",
        "tool_calls": [],
        "timing_ms": 1000,
        "token_usage": {"input_tokens": 0, "output_tokens": 0},
        "metadata": {
            "steps": [{"is_group": True, "cumulative_tokens": 500, "children": []}],
        },
    }
    assert _enrich_trace_for_display(trace, service="") is True
    assert trace["tokens_display"] == "500"


def test_trace_detail_total_tokens_from_steps() -> None:
    trace = {
        "id": "t1",
        "timing_ms": 1000,
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_cost": 0.0},
        "metadata": {
            "model_key": "gpt-5-mini",
            "steps": [{"is_group": True, "cumulative_tokens": 900, "children": []}],
        },
        "tool_calls": [],
        "security_flags": {},
    }
    ctx = build_trace_detail_context(trace, "t1")
    assert ctx["trace"] is not None
    tr = ctx["trace"]
    assert as_int(tr.get("total_tokens")) == 900


def test_apply_resolved_does_not_write_zero_in_out_when_only_total_known() -> None:
    trace = {
        "token_usage": {"input_tokens": 0.0, "output_tokens": 0.0},
        "metadata": {
            "steps": [{"is_group": True, "cumulative_tokens": 500, "children": []}],
        },
    }
    apply_resolved_tokens_to_trace(trace)
    tu = trace["token_usage"]
    assert tu.get("total_tokens") == 500
    assert "input_tokens" not in tu or as_int(tu.get("input_tokens")) == 0


def test_execution_trace_never_derives_root_totals_from_steps() -> None:
    trace = {
        "trace_schema_version": "contextunity.execution-trace/v1",
        "token_usage": {"input_tokens": 0, "output_tokens": 0},
        "steps": [{"tokens_in": 55, "tokens_out": 34}],
    }

    assert resolve_trace_token_totals(trace) == (0, 0, 0)
    apply_resolved_tokens_to_trace(trace)
    assert as_int(trace["token_usage"].get("total_tokens")) == 0


def test_execution_trace_list_uses_brain_cost_micros_without_estimation() -> None:
    trace = {
        "id": "trace-v1",
        "trace_schema_version": "contextunity.execution-trace/v1",
        "agent_id": "router:planner",
        "graph_name": "project:planner",
        "timing_ms": 1,
        "token_usage": {"input_tokens": 12, "output_tokens": 5, "cost_micros": 321},
        "metadata": {"model_key": "unpriced/model"},
        "tool_calls": [],
    }

    assert _enrich_trace_for_display(trace, service="") is True
    assert trace["cost_usd"] == "0.000321"
