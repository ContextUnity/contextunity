"""Public stream replay and graph-state reconstruction contracts."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

import pytest
from contextunity.core.types import is_object_dict, is_object_list

from contextunity.router.cortex.events import BrainEvent
from contextunity.router.cortex.types import ExecutionMetadata, merge_graph_state_update
from contextunity.router.modules.observability.astream_tracer_replay import (
    replay_astream_event_to_tracer,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.service.mixins.execution.helpers import (
    call_legacy_clean_for_trace,
    extract_state_update_from_chain_output,
)


@dataclass(frozen=True)
class AstreamReplayEvent:
    """Typed test fixture for the public LangGraph astream event boundary."""

    event: str
    name: str
    run_id: UUID
    parent_ids: tuple[UUID, ...] = ()
    data: dict[str, object] = field(default_factory=dict)
    metadata: dict[str, object] = field(default_factory=dict)

    def wire(self) -> dict[str, object]:
        wire: dict[str, object] = {
            "event": self.event,
            "name": self.name,
            "run_id": str(self.run_id),
            "parent_ids": [str(parent_id) for parent_id in self.parent_ids],
            "data": self.data,
        }
        if self.metadata:
            wire["metadata"] = self.metadata
        return wire


def replay_events(tracer: BrainAutoTracer, events: Iterable[AstreamReplayEvent]) -> None:
    """Replay a typed event sequence through the public replay boundary."""
    for event in events:
        asyncio.run(replay_astream_event_to_tracer(tracer, event.wire()))


def emitted_trace_sequence(spans: Iterable[object]) -> list[tuple[str, str]]:
    """Flatten the public nested trace output without reading tracer internals."""
    sequence: list[tuple[str, str]] = []
    for span in spans:
        if not is_object_dict(span):
            continue
        node = span.get("node")
        tool = span.get("tool")
        if span.get("is_group") is True and isinstance(node, str):
            sequence.append(("node", node))
        elif span.get("type") == "tool_call" and isinstance(tool, str):
            sequence.append(("tool", tool))
        children = span.get("children")
        if is_object_list(children):
            sequence.extend(emitted_trace_sequence(children))
    return sequence


def test_extract_state_update_preserves_non_json_row_values() -> None:
    created_at = datetime(2024, 1, 2, 12, 0, 0)
    chain_output: dict[str, object] = {
        "intermediate_results": {"tool_execution": {"rows": [{"created_at": created_at}]}},
        "final_output": {"rows": [{"created_at": created_at}]},
    }

    update = extract_state_update_from_chain_output(chain_output)

    assert update["intermediate_results"] == {
        "tool_execution": {"rows": [{"created_at": created_at}]}
    }
    assert update["final_output"] == {"rows": [{"created_at": created_at}]}


def test_replay_uses_project_metadata_for_nested_step_output() -> None:
    tracer = BrainAutoTracer()
    graph_run_id = uuid4()
    planner_run_id = uuid4()
    trace_metadata: ExecutionMetadata = {
        "project_id": "project-1",
        "project_config": {
            "policy": {"max_attempts": 2, "operator_prompt": "do not persist"},
            "graph": {"main": {"name": "main", "_prompts": "do not persist"}},
            "tools": [
                {
                    "name": "medical_sql",
                    "type": "federated",
                    "config": {"limit": 10, "schema_description": "do not persist"},
                }
            ],
        },
    }
    trace_payload = call_legacy_clean_for_trace(trace_metadata)
    serialized_trace_payload = json.dumps(trace_payload)
    normalized_payload: object = json.loads(serialized_trace_payload)
    assert is_object_dict(normalized_payload)
    assert list(normalized_payload) == ["project_id", "project_config"]
    assert normalized_payload["project_id"] == "project-1"
    project_config = normalized_payload["project_config"]
    assert is_object_dict(project_config)
    assert list(project_config) == ["policy", "graph", "tools"]
    assert project_config["policy"] == {
        "max_attempts": 2,
        "operator_prompt": "**REDACTED**",
    }
    assert project_config["graph"] == {"main": {"name": "main", "_prompts": "**REDACTED**"}}
    assert project_config["tools"] == [
        {
            "name": "medical_sql",
            "type": "federated",
            "config": {"limit": 10, "schema_description": "**REDACTED**"},
        }
    ]

    replay_events(
        tracer,
        (
            AstreamReplayEvent("on_chain_start", "LangGraph", graph_run_id, data={"input": {}}),
            AstreamReplayEvent(
                "on_chain_start",
                "planner",
                planner_run_id,
                parent_ids=(graph_run_id,),
                data={
                    "input": {
                        "project_config": {
                            "project_id": "project-1",
                            "nodes": [{"prompt_ref": "planner"}],
                        }
                    }
                },
                metadata={"langgraph_node": "project-planner"},
            ),
        ),
    )

    steps = tracer.get_nested_steps()
    assert len(steps) == 1
    assert steps[0]["id"] == planner_run_id
    assert steps[0]["node"] == "project-planner"
    assert steps[0]["is_group"] is True


def test_merge_graph_state_update_adds_messages_to_empty_state() -> None:
    from langchain_core.messages import AIMessage

    incoming_message = AIMessage(content="ok")
    update: dict[str, object] = {"messages": [incoming_message]}

    merged = merge_graph_state_update({}, update)

    messages = merged["messages"]
    assert is_object_list(messages)
    assert len(messages) == 1
    assert messages[0] is incoming_message
    assert incoming_message.text == "ok"


def test_merge_graph_state_update_preserves_prior_intermediate_values() -> None:
    accumulated: dict[str, object] = {
        "intermediate_results": {
            "planner": {"sql": "SELECT 1", "status": "draft"},
            "prior_tool": {"rows": [{"id": 0}]},
        },
        "final_output": {"purpose": "test"},
    }
    update: dict[str, object] = {
        "intermediate_results": {
            "planner": {"sql": "SELECT 2"},
            "tool_execution": {"rows": [{"id": 1}]},
        },
        "final_output": {"rows": [{"id": 1}]},
    }

    merged = merge_graph_state_update(accumulated, update)

    assert merged["intermediate_results"] == {
        "planner": {"sql": "SELECT 2"},
        "prior_tool": {"rows": [{"id": 0}]},
        "tool_execution": {"rows": [{"id": 1}]},
    }
    assert merged["final_output"] == {"rows": [{"id": 1}]}


def test_replay_astream_event_emits_ordered_node_and_tool_trace() -> None:
    tracer = BrainAutoTracer()
    graph_run_id = uuid4()
    planner_run_id = uuid4()
    planner_tool_run_id = uuid4()
    reviewer_run_id = uuid4()
    reviewer_tool_run_id = uuid4()

    events = (
        AstreamReplayEvent("on_chain_start", "LangGraph", graph_run_id, data={"input": {}}),
        AstreamReplayEvent(
            "on_chain_start", "planner", planner_run_id, (graph_run_id,), {"input": {}}
        ),
        AstreamReplayEvent(
            "on_chain_end",
            "planner",
            planner_run_id,
            (graph_run_id,),
            {"output": {"final_output": {"sql": "SELECT 1"}}},
        ),
        AstreamReplayEvent(
            "on_custom_event",
            "brain_event",
            planner_tool_run_id,
            (planner_run_id,),
            {
                "event": BrainEvent(
                    type="tool_result",
                    node="tool_execution",
                    data={
                        "status": "ok",
                        "duration_ms": 42,
                        "tool_binding": "federated:medical_sql",
                        "result": {"rows": [{"id": 1}]},
                    },
                )
            },
        ),
        AstreamReplayEvent(
            "on_chain_start", "reviewer", reviewer_run_id, (graph_run_id,), {"input": {}}
        ),
        AstreamReplayEvent(
            "on_chain_end",
            "reviewer",
            reviewer_run_id,
            (graph_run_id,),
            {"output": {"final_output": {"approved": True}}},
        ),
        AstreamReplayEvent(
            "on_custom_event",
            "brain_event",
            reviewer_tool_run_id,
            (reviewer_run_id,),
            {
                "event": BrainEvent(
                    type="tool_result",
                    node="reviewer_tool",
                    data={
                        "status": "ok",
                        "duration_ms": 7,
                        "tool_binding": "policy:review",
                        "result": {"approved": True},
                    },
                )
            },
        ),
    )

    replay_events(tracer, events)

    steps = tracer.get_nested_steps()
    assert emitted_trace_sequence(steps) == [
        ("node", "planner"),
        ("tool", "federated:medical_sql"),
        ("node", "reviewer"),
        ("tool", "policy:review"),
    ]
    assert tracer.get_tool_calls_summary() == [
        {"tool": "federated:medical_sql", "status": "ok"},
        {"tool": "policy:review", "status": "ok"},
    ]


pytestmark = pytest.mark.ordinary
