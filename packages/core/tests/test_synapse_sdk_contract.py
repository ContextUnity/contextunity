"""Public BrainClient QuerySynapses readback contract."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue, is_json_dict
from google.protobuf.json_format import MessageToDict


class _UnaryRpc(Protocol):
    async def __call__(
        self,
        request: contextunit_pb2.ContextUnit,
        metadata: object = None,
    ) -> contextunit_pb2.ContextUnit: ...


class _StreamingRpc(Protocol):
    def __call__(
        self,
        request: contextunit_pb2.ContextUnit,
        metadata: object = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]: ...


@dataclass
class _RpcCapture:
    payload: JsonDict = field(default_factory=dict)
    provenance: tuple[str, ...] = ()
    rpc_name: str | None = None


class _RecordingChannel:
    """External transport boundary driven by the generated BrainServiceStub."""

    def __init__(self, *, capture: _RpcCapture, streams: dict[str, list[ContextUnitPayload]]) -> None:
        self._capture = capture
        self._streams = streams

    def unary_unary(self, path: str, **_options: object) -> _UnaryRpc:
        async def invoke(
            request: contextunit_pb2.ContextUnit,
            metadata: object = None,
        ) -> contextunit_pb2.ContextUnit:
            _ = (path, request, metadata)
            raise AssertionError("QuerySynapses is a unary-stream RPC")

        return invoke

    def unary_stream(self, path: str, **_options: object) -> _StreamingRpc:
        async def invoke(
            request: contextunit_pb2.ContextUnit,
            metadata: object = None,
        ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
            _ = metadata
            rpc_name = path.rsplit("/", maxsplit=1)[-1]
            self._capture.rpc_name = rpc_name
            self._capture.payload = _as_payload(MessageToDict(request.payload))
            self._capture.provenance = tuple(request.provenance)
            for item in self._streams[rpc_name]:
                yield _unit(item)

        return invoke

    def stream_stream(self, path: str, **_options: object) -> _StreamingRpc:
        return self.unary_stream(path, **_options)

    async def close(self) -> None:
        return None


def _bearer() -> str:
    return "test-token"


def _as_payload(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise TypeError("expected JSON object payload")
    return dict(value)


def _unit(payload: ContextUnitPayload) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _connect(
    monkeypatch: pytest.MonkeyPatch,
    *,
    streams: dict[str, list[ContextUnitPayload]],
) -> tuple[BrainClient, _RpcCapture]:
    capture = _RpcCapture()
    channel = _RecordingChannel(capture=capture, streams=streams)

    def create_recording_channel(target: str) -> _RecordingChannel:
        _ = target
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_recording_channel)
    return BrainClient(host="localhost:9", token=_bearer), capture


def _record_payload() -> ContextUnitPayload:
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


def _mutated_record(field_name: str, value: JsonValue) -> ContextUnitPayload:
    payload = dict(_record_payload())
    payload[field_name] = value
    return payload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field_name", "value"),
    (
        ("id", "not-a-uuid"),
        ("agent_id", 7),
        ("created_at", "not-a-timestamp"),
        ("created_at", "2026-01-01T00:00:00"),
        ("q_action", "not-a-q"),
        ("q_action", 1.5),
        ("action_data", []),
        ("metadata", []),
        ("graph_name", 1),
        ("unexpected", "x"),
    ),
)
async def test_query_synapses_rejects_corrupt_wire_rows(
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
    value: JsonValue,
) -> None:
    client, captured = _connect(
        monkeypatch,
        streams={"QuerySynapses": [_mutated_record(field_name, value)]},
    )

    with pytest.raises(ValueError, match="BrainSynapse"):
        await client.query_synapses(min_q=0.0)

    assert captured.rpc_name == "QuerySynapses"
    assert captured.provenance == ("sdk:brain_client:query_synapses",)


@pytest.mark.asyncio
async def test_query_synapses_returns_strict_records(monkeypatch: pytest.MonkeyPatch) -> None:
    row = _record_payload()
    client, captured = _connect(
        monkeypatch,
        streams={"QuerySynapses": [row, row, row]},
    )

    records = await client.query_synapses(min_q=0.0, limit=2)

    expected: SynapseRecord = {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "graph_name": None,
        "graph_run_id": None,
        "node_id": None,
        "node_name": None,
        "agent_id": "agent-1",
        "action_type": "tool_call",
        "action_data": {},
        "action_data_ref": None,
        "context_summary": None,
        "thought_trace_ref": None,
        "content_hash": None,
        "client_id": None,
        "node_role": "worker",
        "fault_class": None,
        "status": "active",
        "q_action": 0.5,
        "q_hypothesis": 0.5,
        "q_relevance": 0.5,
        "q_composite": 0.5,
        "scope_path": None,
        "metadata": {},
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    assert records == [expected, expected]
    assert captured.rpc_name == "QuerySynapses"
    assert captured.provenance == ("sdk:brain_client:query_synapses",)
    assert captured.payload["min_q"] == 0.0
    assert captured.payload["limit"] == 2.0
