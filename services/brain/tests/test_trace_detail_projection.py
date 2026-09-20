"""Closed detail projection coverage for admitted terminal trace schemas."""

from __future__ import annotations

import pytest
from contextunity.core.types import JsonDict

from contextunity.brain.storage.trace_detail_projection import control_evidence_for_detail


def _brain_read() -> JsonDict:
    """Build one valid, closed graph-first Brain-read evidence item."""
    return {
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
            "source": "graph_then_vector",
            "fallback": "vector_once",
            "matched_ref_count": 0,
        },
    }


def test_v1_projects_only_closed_brain_reads() -> None:
    """The sole admitted schema returns only validated Brain-read evidence."""
    brain_read = _brain_read()

    projection = control_evidence_for_detail(
        "contextunity.execution-trace/v1",
        {
            "brain_reads": [brain_read],
            "node_attempts": 8,
            "raw_content": "must not be exposed",
        },
    )

    assert projection == {"brain_reads": [brain_read]}


def test_malformed_brain_reads_are_omitted_from_v1_detail() -> None:
    """An invalid persisted v1 read cannot leak through the safe projection."""
    brain_read = _brain_read()

    projection = control_evidence_for_detail(
        "contextunity.execution-trace/v1",
        {"brain_reads": [brain_read, {"query_kind": "graph_first"}]},
    )

    assert projection == {"brain_reads": [brain_read]}


@pytest.mark.parametrize("version", range(2, 10))
def test_non_v1_raw_input_has_no_detail_projection(version: int) -> None:
    """The exact v1 fence rejects every legacy or future schema."""
    assert (
        control_evidence_for_detail(
            f"contextunity.execution-trace/v{version}", {"brain_reads": [_brain_read()]}
        )
        is None
    )
