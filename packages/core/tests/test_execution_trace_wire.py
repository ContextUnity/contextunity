"""JSON wire contracts for closed execution-trace control evidence."""

from __future__ import annotations

import json

from contextunity.core.sdk.types import (
    BrainReadEvidenceWirePayload,
    GraphFirstRetrievalExplanationWirePayload,
)


def test_brain_read_control_payload_is_json_serializable() -> None:
    """Router can emit the closed L3 payload without serializing a Pydantic model."""
    explanation: GraphFirstRetrievalExplanationWirePayload = {
        "outcome": "no_evidence",
        "source": "graph",
        "fallback": "none",
        "matched_ref_count": 0,
    }
    payload: BrainReadEvidenceWirePayload = {
        "query_kind": "graph_first",
        "requested_depth": "standard",
        "effective_depth": "standard",
        "outcome": "no_evidence",
        "degraded": False,
        "queue_wait_ms": 0,
        "duration_ms": 0,
        "retryable": False,
        "fault_ref": None,
        "retrieval_explanation": explanation,
    }

    assert json.loads(json.dumps(payload)) == payload
