"""Canonical v1 dashboard projection denial cases."""

from __future__ import annotations

from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context


def test_v1_reader_drops_malformed_or_raw_brain_read_evidence() -> None:
    """Never retain malformed graph-first evidence on the dashboard trace view."""
    forbidden_content = "must never be rendered"
    trace: JsonDict = {
        "id": "trace-v1-malformed",
        "trace_schema_version": "contextunity.execution-trace/v1",
        "timing_ms": 1,
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "steps": [],
        "metadata": {"user_query": forbidden_content},
        "security_flags": {},
        "prompt_evidence": [],
        "control_evidence": {
            "brain_reads": [
                {
                    "query_kind": "graph_first",
                    "requested_depth": "standard",
                    "effective_depth": "standard",
                    "outcome": "no_evidence",
                    "degraded": False,
                    "queue_wait_ms": 0,
                    "duration_ms": 0,
                    "retryable": False,
                    "fault_ref": None,
                    "retrieval_explanation": {
                        "outcome": "no_evidence",
                        "source": "graph",
                        "fallback": "none",
                        "matched_ref_count": 0,
                    },
                    "raw_content": forbidden_content,
                    "refs": ["forbidden-reference"],
                }
            ]
        },
    }

    detail = build_trace_detail_context(trace, "trace-v1-malformed")
    rendered = detail["trace"]

    assert rendered is not None
    assert rendered["raw_metadata"] == {}
    assert rendered["brain_reads"] == []
    assert rendered["control_evidence"] == {"brain_reads": []}
