"""Tests for canonical execution-trace/v1 token resolution."""

from __future__ import annotations

import pytest
from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.pages.tokens import (
    apply_resolved_tokens_to_trace,
    resolve_trace_token_totals,
)


def test_v1_never_derives_root_totals_from_legacy_like_step_fields() -> None:
    """Canonical root usage stays authoritative even beside ignored legacy metadata."""
    trace: JsonDict = {
        "trace_schema_version": "contextunity.execution-trace/v1",
        "token_usage": {"input_tokens": 0, "output_tokens": 0},
        "metadata": {
            "steps": [{"is_group": True, "cumulative_tokens": 89, "children": []}],
        },
    }

    assert resolve_trace_token_totals(trace) == (0, 0, 0)
    apply_resolved_tokens_to_trace(trace)
    assert as_json_dict(trace.get("token_usage")) == {
        "input_tokens": 0,
        "output_tokens": 0,
    }
    assert trace["tokens_display"] == ""
    assert trace["total_tokens"] == 0


@pytest.mark.parametrize("version", range(2, 7))
def test_non_v1_trace_token_resolution_fails_closed(version: int) -> None:
    """No legacy schema can enter the root-token dashboard projection."""
    trace: JsonDict = {
        "trace_schema_version": f"contextunity.execution-trace/v{version}",
        "token_usage": {"input_tokens": 0, "output_tokens": 0},
        "metadata": {"steps": [{"tokens": 89}]},
    }

    with pytest.raises(ValueError, match="canonical execution-trace/v1"):
        resolve_trace_token_totals(trace)
    assert as_json_dict(trace["token_usage"]) == {"input_tokens": 0, "output_tokens": 0}
