"""Generated-stub BrainClient contract for unary RetrieveContext."""

from dataclasses import dataclass
from uuid import uuid4

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.context_retrieval import RetrieveContextBudget, RetrieveContextRequest
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload, JsonDict
from google.protobuf.json_format import MessageToDict

pytestmark = pytest.mark.unit


@dataclass
class _Trace:
    method: str = ""
    request: JsonDict | None = None
    provenance: list[str] | None = None


class _Rpc:
    def __init__(self, trace: _Trace, response: ContextUnitPayload, method: str) -> None:
        self.trace = trace
        self.response = response
        self.method = method

    async def __call__(
        self, request: contextunit_pb2.ContextUnit, metadata: object = None
    ) -> contextunit_pb2.ContextUnit:
        self.trace.method = self.method
        self.trace.request = MessageToDict(request.payload)
        self.trace.provenance = list(request.provenance)
        return ContextUnit(payload=self.response).to_protobuf(contextunit_pb2)


class _Channel:
    def __init__(self, trace: _Trace, response: ContextUnitPayload) -> None:
        self.trace = trace
        self.response = response

    def unary_unary(self, method: str, *args: object, **kwargs: object) -> _Rpc:
        _ = (args, kwargs)
        return _Rpc(self.trace, self.response, method.rsplit("/", maxsplit=1)[-1])

    def unary_stream(self, method: str, *args: object, **kwargs: object) -> _Rpc:
        _ = (args, kwargs)
        return _Rpc(self.trace, self.response, method.rsplit("/", maxsplit=1)[-1])

    def stream_stream(self, method: str, *args: object, **kwargs: object) -> _Rpc:
        _ = (args, kwargs)
        return _Rpc(self.trace, self.response, method.rsplit("/", maxsplit=1)[-1])

    async def close(self) -> None:
        return None


def _result_payload() -> ContextUnitPayload:
    return {
        "decision": "applied",
        "items": [
            {
                "kind": "markdown",
                "engram_id": str(uuid4()),
                "revision": 1,
                "source_hash": "a" * 64,
                "parent_content_hash": "b" * 64,
                "text": "bounded context",
            }
        ],
        "facts": [{"key": "status", "value": "current"}],
        "explanation": {
            "outcome": "context_applied",
            "source": "graph",
            "fallback": "none",
            "matched_ref_count": 1,
        },
    }


def _connect(monkeypatch: pytest.MonkeyPatch) -> tuple[BrainClient, _Trace]:
    trace = _Trace()

    def create_channel(
        target: str,
        config: object | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> _Channel:
        _ = (target, config, tls_server_name_override)
        return _Channel(trace, _result_payload())

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_channel)
    return BrainClient(host="localhost:9", token=lambda: "test-token"), trace


@pytest.mark.asyncio
async def test_retrieve_context_calls_generated_unary_stub_with_closed_wire_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, trace = _connect(monkeypatch)

    result = await client.retrieve_context(
        RetrieveContextRequest(
            query_text="bounded query",
            scope=SearchScope(mode="tenant"),
            budget=RetrieveContextBudget(),
        )
    )

    assert result.decision == "applied"
    assert result.items[0].kind == "markdown"
    assert trace.method == "RetrieveContext"
    assert trace.request == {
        "query_text": "bounded query",
        "scope": {"mode": "tenant"},
        "budget": {
            "max_keyword_cells": 50.0,
            "max_semantic_cells": 20.0,
            "max_engrams": 5.0,
            "max_graph_hops": 3.0,
            "max_facts": 20.0,
            "rrf_enabled": False,
            "rrf_k": 60.0,
            "max_context_bytes": 65_536.0,
        },
    }
    assert trace.provenance == ["sdk:brain_client:retrieve_context"]
