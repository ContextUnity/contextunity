"""Brain ingress coverage for the closed graph-first execution trace v7."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from contextunity.core.types import JsonDict, JsonValue, is_json_dict
from pydantic import ValidationError
from services.brain.tests._payload_terminal_fixtures import (
    empty_control_evidence,
    terminal_trace_wire,
)

from contextunity.brain.payloads import LogTracePayload
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _brain_reads(trace: JsonDict) -> list[JsonValue]:
    """Return the validated Brain-read list from terminal control evidence."""
    control_evidence = trace.get("control_evidence")
    assert is_json_dict(control_evidence)
    brain_reads = control_evidence.get("brain_reads")
    assert isinstance(brain_reads, list)
    return brain_reads


def _first_brain_read(trace: JsonDict) -> JsonDict:
    """Return the required first closed Brain-read entry from terminal evidence."""
    brain_reads = _brain_reads(trace)
    assert brain_reads
    brain_read = brain_reads[0]
    assert is_json_dict(brain_read)
    return brain_read


def _v7_graph_first_trace() -> JsonDict:
    """Build one valid raw-content-free v7 terminal trace."""
    wire = terminal_trace_wire()
    wire["schema_version"] = "contextunity.execution-trace/v7"
    wire["steps"] = [
        {
            "sequence": 0,
            "attempt_id": "33333333-3333-4333-8333-333333333333",
            "kind": "control",
            "name": "router_censor",
            "status": "succeeded",
            "duration_ms": 1,
            "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
            "control_action": "continue",
            "control_reason": "policy_continue",
            "evidence_refs": ["policy:" + "a" * 64],
        }
    ]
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
    verdict: JsonDict = {
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "verifier_ref": "unit",
        "verifier_evidence_refs": ["unit"],
        "fault_class": None,
        "attribution_candidates": [],
        "node_attempts": 0,
        "model_attempts": 0,
        "tool_attempts": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_micros": 0,
        "duration_ms": 1,
    }
    material: JsonDict = {
        "trace_id": wire["trace_id"],
        "graph_run_id": wire["graph_run_id"],
        **verdict,
    }
    verdict["verdict_digest"] = hashlib.sha256(
        json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    wire["final_verdict"] = verdict
    return wire


def test_v7_accepts_only_closed_graph_first_retrieval_explanation() -> None:
    """Graph-first evidence is durable only as its bounded closed explanation."""
    wire = _v7_graph_first_trace()

    terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace

    assert terminal is not None
    assert terminal.schema_version == "contextunity.execution-trace/v7"
    assert terminal.control_evidence is not None
    assert terminal.control_evidence.brain_reads[0].retrieval_explanation is not None

    explanation = _first_brain_read(wire).get("retrieval_explanation")
    assert is_json_dict(explanation)
    explanation["raw_content"] = "must never persist"
    with pytest.raises(ValidationError, match="Extra inputs"):
        LogTracePayload.model_validate({"terminal_trace": wire})


def test_v7_accepts_graph_first_root_evidence_without_control_step() -> None:
    """C0-on v7 persistence does not require a disabled final control node."""
    wire = _v7_graph_first_trace()
    wire["steps"] = []
    del wire["final_verdict"]

    terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace

    assert terminal is not None
    assert terminal.control_evidence is not None
    assert terminal.control_evidence.brain_reads[0].query_kind == "graph_first"


def test_v7_without_control_step_still_requires_root_evidence() -> None:
    """The v7 control-step exception never makes root evidence optional."""
    wire = _v7_graph_first_trace()
    wire["steps"] = []
    del wire["final_verdict"]
    del wire["control_evidence"]

    with pytest.raises(
        ValidationError, match="execution trace v5/v6/v7 requires root control evidence"
    ):
        LogTracePayload.model_validate({"terminal_trace": wire})


@pytest.mark.parametrize("version", ("v5", "v6"))
def test_v5_v6_still_require_a_control_step(version: str) -> None:
    """The v7 exception must not weaken legacy control-step requirements."""
    wire = _v7_graph_first_trace()
    wire["schema_version"] = f"contextunity.execution-trace/{version}"
    wire["steps"] = []
    control = wire["control_evidence"]
    assert isinstance(control, dict)
    control["brain_reads"] = []
    if version == "v5":
        del wire["final_verdict"]

    with pytest.raises(ValidationError, match="control steps require exactly"):
        LogTracePayload.model_validate({"terminal_trace": wire})


@pytest.mark.asyncio
async def test_v7_graph_first_without_control_step_persists_root_evidence(tmp_path: Path) -> None:
    """The v7 root evidence survives terminal persistence without a control step."""
    wire = _v7_graph_first_trace()
    wire["steps"] = []
    del wire["final_verdict"]
    terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace

    assert terminal is not None
    store = SqliteBrainStore(db_path=str(tmp_path / "v7-no-control.sqlite3"), vector_dim=8)
    terminal_wire = terminal.model_dump(mode="json", exclude_unset=True)
    digest_material = dict(terminal_wire)
    del digest_material["digest"]
    terminal_wire["digest"] = hashlib.sha256(
        json.dumps(
            digest_material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()

    receipt = await store.finalize_execution_trace(terminal_trace=terminal_wire)
    rows = await store.get_traces(tenant_id="tenant-a", user_id="user-a")

    assert receipt["outcome"] == "created"
    assert _first_brain_read(rows[0])["query_kind"] == "graph_first"


@pytest.mark.asyncio
async def test_v7_graph_first_without_final_verdict_accepts_and_persists(tmp_path: Path) -> None:
    """Graph-first v7 evidence is durable even when the final node is disabled."""
    wire = _v7_graph_first_trace()
    del wire["final_verdict"]

    validated = LogTracePayload.model_validate({"terminal_trace": wire})
    terminal = validated.terminal_trace

    assert terminal is not None
    store = SqliteBrainStore(db_path=str(tmp_path / "v7-no-final.sqlite3"), vector_dim=8)
    terminal_wire = terminal.model_dump(mode="json", exclude_unset=True)
    digest_material = dict(terminal_wire)
    del digest_material["digest"]
    terminal_wire["digest"] = hashlib.sha256(
        json.dumps(
            digest_material,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    receipt = await store.finalize_execution_trace(terminal_trace=terminal_wire)
    rows = await store.get_traces(tenant_id="tenant-a", user_id="user-a")

    assert receipt["outcome"] == "created"
    assert rows[0]["trace_schema_version"] == "contextunity.execution-trace/v7"
    assert "final_verdict" not in terminal_wire
    assert rows[0]["final_verdict"] == {}


def test_v6_still_requires_final_verdict() -> None:
    """The v7 optional-verdict rule must not weaken v6 final semantics."""
    wire = _v7_graph_first_trace()
    wire["schema_version"] = "contextunity.execution-trace/v6"
    del wire["final_verdict"]
    control = wire["control_evidence"]
    assert isinstance(control, dict)
    control["brain_reads"] = []

    with pytest.raises(ValidationError, match="execution trace v6 requires FinalVerdict"):
        LogTracePayload.model_validate({"terminal_trace": wire})


@pytest.mark.parametrize("version", range(1, 6))
def test_v1_to_v5_still_reject_final_verdict(version: int) -> None:
    """The optional v7 verdict must not admit FinalVerdict on legacy schemas."""
    wire = _v7_graph_first_trace()
    wire["schema_version"] = f"contextunity.execution-trace/v{version}"
    if version < 5:
        wire["steps"] = []
        del wire["control_evidence"]
    else:
        control = wire["control_evidence"]
        assert isinstance(control, dict)
        control["brain_reads"] = []

    with pytest.raises(
        ValidationError, match="FinalVerdict requires exactly execution trace v6 or v7"
    ):
        LogTracePayload.model_validate({"terminal_trace": wire})


def test_unknown_trace_schema_remains_rejected() -> None:
    """Optional v7 verdicts do not admit a future, unvalidated schema version."""
    wire = _v7_graph_first_trace()
    wire["schema_version"] = "contextunity.execution-trace/v8"
    del wire["final_verdict"]

    with pytest.raises(ValidationError):
        LogTracePayload.model_validate({"terminal_trace": wire})


def test_v6_rejects_graph_first_retrieval_evidence() -> None:
    """Graph-first reads and their explanation are exclusive to v7."""
    wire = _v7_graph_first_trace()
    wire["schema_version"] = "contextunity.execution-trace/v6"

    with pytest.raises(
        ValidationError, match="graph-first retrieval evidence requires execution trace v7"
    ):
        LogTracePayload.model_validate({"terminal_trace": wire})


def test_v7_reconstructs_only_the_validated_core_brain_read_wire() -> None:
    """Brain reconstructs the v7 JSON payload through Core's strict wire model."""
    from contextunity.core import BrainReadEvidenceWire, GraphFirstRetrievalExplanationWire

    explanation = GraphFirstRetrievalExplanationWire(
        outcome="no_evidence",
        source="graph",
        fallback="none",
        matched_ref_count=0,
    )
    read = BrainReadEvidenceWire(
        query_kind="graph_first",
        requested_depth="standard",
        effective_depth="standard",
        outcome="no_evidence",
        degraded=False,
        queue_wait_ms=0,
        duration_ms=0,
        retryable=False,
        fault_ref=None,
        retrieval_explanation=explanation,
    )
    wire = _v7_graph_first_trace()
    control = wire["control_evidence"]
    assert isinstance(control, dict)
    control["brain_reads"] = [read.model_dump(mode="json")]

    terminal = LogTracePayload.model_validate({"terminal_trace": wire}).terminal_trace

    assert terminal is not None
    assert terminal.control_evidence is not None
    assert terminal.control_evidence.brain_reads[0].retrieval_explanation == explanation

    malformed = read.model_dump(mode="json")
    malformed["raw_content"] = "must be rejected"
    control["brain_reads"] = [malformed]
    with pytest.raises(ValidationError, match="Extra inputs"):
        LogTracePayload.model_validate({"terminal_trace": wire})
