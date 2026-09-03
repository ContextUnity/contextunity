"""Tests for GraphState ``_token_usage`` reducer."""

from __future__ import annotations

import pytest

from contextunity.router.cortex.types import merge_graph_state_update


def test_graph_state_merge_prefers_latest_token_total() -> None:
    merged = merge_graph_state_update(
        {"_token_usage": {"input_tokens": 10, "output_tokens": 5, "total_cost": 0.001}},
        {"_token_usage": {"input_tokens": 110, "output_tokens": 55, "total_cost": 0.011}},
    )
    assert merged["_token_usage"] == {"input_tokens": 110, "output_tokens": 55, "total_cost": 0.011}


pytestmark = pytest.mark.ordinary
