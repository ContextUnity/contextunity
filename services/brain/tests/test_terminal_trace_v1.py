"""Brain ingress coverage for canonical graph-first execution trace v1."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.sdk.execution_trace import terminal_trace_digest
from contextunity.core.types import JsonDict, JsonValue, is_json_dict
from pydantic import ValidationError
from services.brain.tests._payload_terminal_fixtures import (
    empty_control_evidence,
    terminal_trace_wire,
)

from contextunity.brain.payloads import LogTracePayload
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _brain_reads(trace: JsonDict) -> list[JsonValue]:
    control_evidence = trace.get("control_evidence")
    assert is_json_dict(control_evidence)
    brain_reads = control_evidence.get("brain_reads")
    assert isinstance(brain_reads, list)
    return brain_reads


def _v1_graph_first_trace() -> JsonDict:
    wire = terminal_trace_wire()
    control = empty_control_evidence()
    control["brain_reads"] = [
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
        }
    ]
    wire["control_evidence"] = control
    return wire


def test_v1_accepts_only_closed_graph_first_retrieval_explanation() -> None:
    wire = _v1_graph_first_trace()

    terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace

    assert terminal is not None
    assert terminal.schema_version == "contextunity.execution-trace/v1"
    assert terminal.control_evidence.brain_reads[0].retrieval_explanation is not None

    explanation = _brain_reads(wire)[0]
    assert is_json_dict(explanation)
    retrieval = explanation.get("retrieval_explanation")
    assert is_json_dict(retrieval)
    retrieval["raw_content"] = "must never persist"
    with pytest.raises(ValidationError):
        LogTracePayload.model_validate({"terminal_trace": wire})


def test_v1_requires_root_evidence() -> None:
    wire = _v1_graph_first_trace()
    wire.pop("control_evidence")

    with pytest.raises(ValidationError):
        LogTracePayload.model_validate({"terminal_trace": wire})


@pytest.mark.asyncio
async def test_v1_graph_first_root_evidence_persists(tmp_path: Path) -> None:
    wire = _v1_graph_first_trace()
    wire["digest"] = terminal_trace_digest(wire)
    store = SqliteBrainStore(db_path=str(tmp_path / "v1-graph-first.sqlite3"), vector_dim=8)

    receipt = await store.finalize_execution_trace(terminal_trace=wire)
    rows = await store.get_traces(tenant_id="tenant-a", user_id="user-a")

    assert receipt["outcome"] == "created"
    query = _brain_reads(rows[0])[0]
    assert is_json_dict(query)
    assert query["query_kind"] == "graph_first"


def test_noncanonical_trace_schema_is_rejected() -> None:
    wire = _v1_graph_first_trace()
    wire["schema_version"] = "contextunity.execution-trace/v2"

    with pytest.raises(ValidationError):
        LogTracePayload.model_validate({"terminal_trace": wire})
