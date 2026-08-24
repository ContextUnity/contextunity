"""Strict BrainSynapse SDK readback contract tests."""

from __future__ import annotations

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.sdk.clients.brain.synapses import SynapseMixin, _parse_synapse_record
from contextunity.core.sdk.contextunit import ContextUnit


def _payload() -> dict[str, object]:
    return {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "agent_id": "agent-1",
        "action_type": "tool_call",
        "action_data": {},
        "node_role": "worker",
        "status": "active",
        "q_action": 0.5,
        "q_hypothesis": 0.5,
        "q_relevance": 0.5,
        "q_composite": 0.5,
        "metadata": {},
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "graph_name": None,
        "graph_run_id": None,
        "node_id": None,
        "node_name": None,
        "action_data_ref": None,
        "context_summary": None,
        "thought_trace_ref": None,
        "content_hash": None,
        "client_id": None,
        "fault_class": None,
        "scope_path": None,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field_name", "value"),
    (
        ("id", "not-a-uuid"),
        ("agent_id", 7),
        ("created_at", "not-a-timestamp"),
        ("q_action", "not-a-q"),
        ("action_data", []),
        ("metadata", []),
    ),
)
async def test_query_synapses_rejects_corrupt_wire_rows(field_name: str, value: object) -> None:
    payload = _payload()
    payload[field_name] = value

    class _Stub:
        async def QuerySynapses(self, _request: object, *, metadata: object):
            del metadata
            yield ContextUnit(payload=payload).to_protobuf(contextunit_pb2)

    client = SynapseMixin()
    client._stub = _Stub()
    client._cu_pb2 = contextunit_pb2
    client._get_metadata = lambda: ()

    with pytest.raises(ValueError, match="BrainSynapse"):
        await client.query_synapses(min_q=0.0)


def test_query_synapses_rejects_nonfinite_q_before_constructing_a_record() -> None:
    payload = _payload()
    payload["q_action"] = float("inf")

    with pytest.raises(ValueError, match="finite Q-value"):
        _parse_synapse_record(payload)
