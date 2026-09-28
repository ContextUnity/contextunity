"""JSON wire contracts for closed execution-trace control evidence."""

from __future__ import annotations

import json

import pytest
from contextunity.core.sdk.execution_trace import terminal_trace_digest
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


def test_terminal_trace_digest_accepts_wire_and_admitted_provider_counters() -> None:
    """Brain's admitted integer counters retain Router's wire digest."""
    content: dict[str, object] = {
        "schema_version": "contextunity.execution-trace/v1",
        "trace_id": "trace",
        "graph_run_id": "run",
        "tenant_id": "tenant",
        "agent_id": "agent",
        "project_id": "project",
        "graph_name": "graph",
        "source_scope_path": "scope",
        "control_evidence": {},
        "steps": [{"usage": {"provider_details": {"values": {"openai.cached_input_tokens": "7"}}}}],
        "usage": {},
    }
    admitted = {
        **content,
        "steps": [{"usage": {"provider_details": {"values": {"openai.cached_input_tokens": 7}}}}],
    }
    assert terminal_trace_digest(content) == terminal_trace_digest(admitted)

    for invalid_counter in (True, -1, 2**64):
        malformed = {
            **content,
            "steps": [{"usage": {"provider_details": {"values": {"openai.cached_input_tokens": invalid_counter}}}}],
        }
        with pytest.raises(ValueError, match="provider counter wire"):
            terminal_trace_digest(malformed)
