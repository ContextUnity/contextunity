"""Tests for trace token resolution from metadata.steps."""

from __future__ import annotations

import pytest
from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.pages.tokens import (
    apply_resolved_tokens_to_trace,
    resolve_trace_token_totals,
)


@pytest.mark.parametrize("version", range(1, 7))
def test_execution_trace_never_derives_root_totals_from_legacy_steps(version: int) -> None:
    trace: JsonDict = {
        "trace_schema_version": f"contextunity.execution-trace/v{version}",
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
