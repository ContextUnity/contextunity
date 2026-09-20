"""Typed durable fixtures for outcome-observation storage tests."""

from __future__ import annotations

from typing import Literal, TypeAlias, TypedDict

from contextunity.core.types import JsonDict, JsonValue

RawSynapseRow: TypeAlias = dict[str, object]


OutcomeObservationWire: TypeAlias = dict[str, object]

DurableQField: TypeAlias = Literal["q_action", "q_hypothesis", "q_relevance"]
DurableQCorruption: TypeAlias = tuple[DurableQField, str, object]


DURABLE_Q_CORRUPTIONS: tuple[DurableQCorruption, ...] = (
    ("q_action", "malformed-string", "not-a-q"),
    ("q_action", "non-finite", "NaN"),
    ("q_action", "out-of-range", 1.5),
    ("q_hypothesis", "malformed-string", "not-a-q"),
    ("q_hypothesis", "non-finite", "NaN"),
    ("q_hypothesis", "out-of-range", 1.5),
    ("q_relevance", "malformed-string", "not-a-q"),
    ("q_relevance", "non-finite", "NaN"),
    ("q_relevance", "out-of-range", 1.5),
)


class TerminalTraceFixture(TypedDict):
    trace_id: str
    tenant_id: str
    agent_id: str
    graph_name: str
    graph_run_id: str
    payload_digest: str
    terminal_status: str
    terminal_reason: str
    trace_schema_version: str
    final_verdict: JsonDict


def terminal_trace_fixture(
    *,
    trace_id: str,
    tenant_id: str,
    graph_run_id: str,
    verdict_digest: str,
    attribution_candidates: list[str],
    fault_class: str | None,
    terminal_status: str = "succeeded",
    terminal_reason: str = "verified_success",
) -> TerminalTraceFixture:
    candidate_json: list[JsonValue] = []
    for candidate in attribution_candidates:
        candidate_json.append(candidate)
    return {
        "trace_id": trace_id,
        "tenant_id": tenant_id,
        "agent_id": "agent-a",
        "graph_name": "project:p:g",
        "graph_run_id": graph_run_id,
        "payload_digest": "c" * 64,
        "terminal_status": terminal_status,
        "terminal_reason": terminal_reason,
        "trace_schema_version": "contextunity.execution-trace/v1",
        "final_verdict": {
            "verdict_digest": verdict_digest,
            "attribution_candidates": candidate_json,
            "fault_class": fault_class,
        },
    }
