"""CU-383 v7 execution-trace read compatibility contract."""

from __future__ import annotations

import pytest
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.pages.tokens import resolve_trace_token_totals
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context


def _trace(
    schema_version: str,
    *,
    metadata: JsonDict,
) -> JsonDict:
    trace: JsonDict = {
        "id": "trace-v7-contract",
        "tenant_id": "tenant-a",
        "project_id": "project-a",
        "agent_id": "router:graph-first",
        "graph_name": "project:project-a:reader",
        "trace_schema_version": schema_version,
        "timing_ms": 1,
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "steps": [],
        "metadata": metadata,
        "security_flags": {},
        "prompt_evidence": [],
    }
    return trace


def test_forge_v7_reader_projects_only_closed_graph_first_evidence() -> None:
    """C8: v7 is a safe closed execution trace, not a legacy metadata trace.

    Mutation detected: omitting v7 from either reader allowlist, accepting a
    raw/ref/unbounded explanation field, or displaying raw metadata fails.
    """
    from contextunity.core import BrainReadEvidenceWire, GraphFirstRetrievalExplanationWire
    from contextunity.core.narrowing import as_json_dict, as_json_dict_list
    from pydantic import ValidationError

    explanation_payload: JsonDict = {
        "outcome": "no_evidence",
        "source": "graph",
        "fallback": "none",
        "matched_ref_count": 0,
    }
    explanation = GraphFirstRetrievalExplanationWire.model_validate(explanation_payload)
    explanation_schema = explanation.model_json_schema()
    assert explanation_schema["additionalProperties"] is False
    assert set(explanation_schema["properties"]) == set(explanation_payload)
    evidence_schema = BrainReadEvidenceWire.model_json_schema()
    assert "query_kind" in evidence_schema["properties"]
    assert "GraphFirstRetrievalExplanationWire" in str(evidence_schema)

    for forbidden_field in ("raw_content", "prompt", "reference", "metadata"):
        with pytest.raises(ValidationError):
            _ = GraphFirstRetrievalExplanationWire.model_validate(
                {**explanation_payload, forbidden_field: "forbidden"}
            )
    with pytest.raises(ValidationError):
        _ = GraphFirstRetrievalExplanationWire.model_validate(
            {**explanation_payload, "matched_ref_count": 1_000_000_000}
        )
    evidence = BrainReadEvidenceWire.model_validate(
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
            "retrieval_explanation": explanation.model_dump(mode="json"),
        }
    )

    trace = _trace(
        "contextunity.execution-trace/v7",
        metadata={
            "user_query": "never render this raw prompt",
            "raw_content": "never render this raw content",
            "reference": "never render this raw reference",
            "model_key": "safe-display-model",
            "steps": [{"tokens": 999}],
        },
    )
    trace["control_evidence"] = {"brain_reads": [evidence.model_dump(mode="json")]}

    detail = build_trace_detail_context(trace, "trace-v7-contract")
    rendered = detail["trace"]
    assert rendered is not None
    assert rendered["raw_metadata"] == {}
    assert rendered["metadata"] == {}
    assert rendered["model_key"] == "safe-display-model"
    rendered_metadata = as_json_dict(rendered["metadata"])
    for forbidden_field in ("user_query", "raw_content", "reference", "steps"):
        assert forbidden_field not in rendered_metadata
    assert rendered["brain_reads"] == [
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
            "retrieval_explanation": explanation_payload,
        }
    ]
    assert "never render this raw prompt" not in str(rendered["raw_metadata"])
    brain_reads = as_json_dict_list(rendered.get("brain_reads"))
    assert len(brain_reads) == 1
    projected = as_json_dict(brain_reads[0].get("retrieval_explanation"))
    assert projected == explanation_payload
    assert "raw_content" not in str(projected)
    assert "reference" not in str(projected)
    # Root zero usage is authoritative; v7 must not reconstruct metadata steps.
    assert resolve_trace_token_totals(trace) == (0, 0, 0)


@pytest.mark.parametrize("version", range(1, 7))
def test_forge_preserves_v1_to_v6_execution_trace_token_semantics(version: int) -> None:
    """C8: adding v7 cannot reclassify the existing closed trace schemas.

    Mutation detected: changing an existing v1-v6 reader classification or
    replacing root usage with display-step token reconstruction is rejected.
    """
    trace = _trace(
        f"contextunity.execution-trace/v{version}",
        metadata={"steps": [{"tokens": 999}]},
    )
    trace["token_usage"] = {"input_tokens": 4, "output_tokens": 3, "cost_micros": 1}
    assert resolve_trace_token_totals(trace) == (4, 3, 7)
    detail = build_trace_detail_context(trace, f"trace-v{version}")
    assert detail["trace"] is not None
    assert detail["trace"]["raw_metadata"] == {}
    assert detail["trace"]["metadata"] == {"steps": [{"tokens": 999}]}
