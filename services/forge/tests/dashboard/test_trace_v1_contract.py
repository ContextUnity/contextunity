"""Canonical v1 execution-trace dashboard contract."""

from __future__ import annotations

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.types import JsonDict, JsonValue

from contextunity.forge.dashboard.pages.tokens import resolve_trace_token_totals
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context


def _trace(
    schema_version: str,
    *,
    metadata: JsonDict,
) -> JsonDict:
    trace: JsonDict = {
        "id": "trace-v1-contract",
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


def test_forge_v1_reader_projects_only_closed_graph_first_evidence() -> None:
    """C8: v1 is a safe closed execution trace, not a legacy metadata trace.

    Mutation detected: accepting a non-v1 schema, a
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
        "contextunity.execution-trace/v1",
        metadata={
            "user_query": "never render this raw prompt",
            "raw_content": "never render this raw content",
            "reference": "never render this raw reference",
            "model_key": "safe-display-model",
            "steps": [{"tokens": 999}],
        },
    )
    trace["control_evidence"] = {"brain_reads": [evidence.model_dump(mode="json")]}

    detail = build_trace_detail_context(trace, "trace-v1-contract")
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
    # Root zero usage is authoritative; v1 must not reconstruct metadata steps.
    assert resolve_trace_token_totals(trace) == (0, 0, 0)


def test_forge_v1_uses_root_usage_without_display_step_reconstruction() -> None:
    """C8: v1 root usage is authoritative over dashboard display data."""
    trace = _trace(
        "contextunity.execution-trace/v1",
        metadata={"steps": [{"tokens": 999}]},
    )
    trace["token_usage"] = {"input_tokens": 4, "output_tokens": 3, "cost_micros": 1}
    assert resolve_trace_token_totals(trace) == (4, 3, 7)
    detail = build_trace_detail_context(trace, "trace-v1")
    assert detail["trace"] is not None
    assert detail["trace"]["raw_metadata"] == {}
    assert detail["trace"]["metadata"] == {}


@pytest.mark.parametrize("version", range(2, 10))
def test_forge_rejects_every_non_v1_trace_schema(version: int) -> None:
    """Dashboard projection has no legacy or future schema adapter."""
    trace = _trace(f"contextunity.execution-trace/v{version}", metadata={})

    with pytest.raises(ValueError, match="canonical execution-trace/v1"):
        build_trace_detail_context(trace, f"trace-v{version}")
    with pytest.raises(ValueError, match="canonical execution-trace/v1"):
        resolve_trace_token_totals(trace)


@pytest.mark.parametrize(
    "schema", [None, "", 1, {}, "legacy_v0", "contextunity.execution-trace/v10"]
)
def test_forge_rejects_missing_malformed_or_non_v1_schema(schema: JsonValue) -> None:
    """Schema discrimination fails closed before any dashboard projection."""
    trace = _trace("contextunity.execution-trace/v1", metadata={})
    trace["trace_schema_version"] = schema

    with pytest.raises(ValueError, match="canonical execution-trace/v1"):
        build_trace_detail_context(trace, "trace-invalid-schema")


def test_forge_rejects_legacy_only_step_fields_without_projection() -> None:
    """A v1 row cannot surface token or content fields outside the canonical step shape."""
    trace = _trace("contextunity.execution-trace/v1", metadata={})
    trace["steps"] = [{"tokens": 999, "args_json": "secret", "result_json": "secret"}]

    with pytest.raises(ValueError, match="malformed canonical v1 trace steps"):
        build_trace_detail_context(trace, "trace-legacy-step")


def test_forge_ignores_legacy_step_extras_on_anotherwise_canonical_v1_step() -> None:
    """Untrusted legacy fields cannot reach the rendered canonical journey."""
    trace = _trace("contextunity.execution-trace/v1", metadata={})
    trace["steps"] = [
        {
            "sequence": 0,
            "attempt_id": "10000000-0000-4000-8000-000000000001",
            "kind": "model",
            "name": "planner",
            "status": "succeeded",
            "duration_ms": 1,
            "usage": {"input_tokens": 1, "output_tokens": 1, "cost_micros": 0},
            "tokens": 999,
            "tokens_in": 999,
            "tokens_out": 999,
            "args_json": "secret",
            "result_json": "secret",
        }
    ]

    rendered = build_trace_detail_context(trace, "trace-canonical-extra")["trace"]

    assert rendered is not None
    step = as_json_dict_list(as_json_dict(rendered)["nested_steps"])[0]
    assert "tokens" not in step
    assert "args_json" not in step
    assert step["input_tokens"] == 1 and step["output_tokens"] == 1
