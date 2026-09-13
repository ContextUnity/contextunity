"""EOF-aware SearchCells SDK decoder and public BrainClient stub seam."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.clients.brain.search_cells import decode_search_cells
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchCellsGateOffError, SearchCellsProtocolError, SearchScope
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from google.protobuf.json_format import MessageToDict


def _bearer() -> str:
    return "test-token"


def _cell_payload(cell_id: str = "cell-1") -> ContextUnitPayload:
    return {
        "kind": "cell",
        "cell": {
            "id": cell_id,
            "tenant_id": "tenant-1",
            "cell_kind": "documentation",
            "content": "bounded content",
            "score": 0.8,
            "source_type": "docs",
            "scope_path": "system.blueprints",
            "metadata": {},
        },
    }


def _summary_payload(decision: str = "applied") -> ContextUnitPayload:
    summary: ContextUnitPayload = {"decision": decision}
    if decision == "applied":
        summary["effective_scope"] = {
            "mode": "descendants",
            "path": "system.blueprints",
            "max_depth": 3,
        }
    return {"kind": "summary", "summary": summary}


async def _stream(*payloads: ContextUnitPayload) -> AsyncIterator[ContextUnit]:
    for payload in payloads:
        yield ContextUnit(payload=payload)


def _as_payload(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise TypeError("expected JSON object payload")
    return value


@dataclass
class _RpcTrace:
    by_rpc: dict[str, JsonDict] = field(default_factory=dict)
    provenance_by_rpc: dict[str, list[str]] = field(default_factory=dict)


class _UnaryRpc:
    def __init__(self, rpc: str) -> None:
        self.rpc = rpc

    async def __call__(
        self,
        req: contextunit_pb2.ContextUnit,
        metadata: object = None,
    ) -> contextunit_pb2.ContextUnit:
        _ = (req, metadata)
        raise AssertionError(f"unexpected unary RPC {self.rpc}")


class _StreamingRpc:
    def __init__(self, transport: "_ExternalTransport", rpc: str) -> None:
        self.transport = transport
        self.rpc = rpc

    async def __call__(
        self,
        req: contextunit_pb2.ContextUnit,
        metadata: object = None,
        timeout: object = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        _ = (metadata, timeout)
        payload = _as_payload(MessageToDict(req.payload))
        self.transport.trace.by_rpc[self.rpc] = payload
        self.transport.trace.provenance_by_rpc[self.rpc] = list(req.provenance)
        for item in self.transport.streams.get(self.rpc, ()):
            yield ContextUnit(payload=item).to_protobuf(contextunit_pb2)


class _ExternalTransport:
    """Typed external transport used by the real generated Brain stub."""

    def __init__(self, *, trace: _RpcTrace, streams: dict[str, tuple[ContextUnitPayload, ...]]) -> None:
        self.trace = trace
        self.streams = streams

    def unary_unary(self, method: str, *args: object, **kwargs: object) -> _UnaryRpc:
        _ = (args, kwargs)
        return _UnaryRpc(method.rsplit("/", maxsplit=1)[-1])

    def unary_stream(self, method: str, *args: object, **kwargs: object) -> _StreamingRpc:
        _ = (args, kwargs)
        return _StreamingRpc(self, method.rsplit("/", maxsplit=1)[-1])

    def stream_stream(self, method: str, *args: object, **kwargs: object) -> _StreamingRpc:
        _ = (args, kwargs)
        return _StreamingRpc(self, method.rsplit("/", maxsplit=1)[-1])

    async def close(self) -> None:
        return None


def _connect(
    monkeypatch: pytest.MonkeyPatch,
    streams: dict[str, tuple[ContextUnitPayload, ...]],
) -> tuple[BrainClient, _RpcTrace]:
    trace = _RpcTrace()

    def create_channel(
        target: str,
        config: object | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> _ExternalTransport:
        _ = (target, config, tls_server_name_override)
        return _ExternalTransport(trace=trace, streams=streams)

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_channel)
    return BrainClient(host="localhost:9", token=_bearer), trace


@pytest.mark.asyncio
async def test_brain_client_search_cells_uses_generated_stub_and_terminal_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, trace = _connect(
        monkeypatch,
        {"SearchCells": (_cell_payload(), _summary_payload())},
    )

    result = await client.search_cells(
        tenant_id="tenant-1",
        query_text="bounded query",
        scope=SearchScope(mode="descendants", path="system.blueprints", max_depth=3),
        cell_kinds=("documentation",),
        source_types=("docs",),
        limit=1,
        retrieval_strategy="keyword",
    )

    assert result.summary.decision == "applied"
    assert tuple(cell.id for cell in result.require_applied()) == ("cell-1",)
    assert trace.by_rpc["SearchCells"] == {
        "tenant_id": "tenant-1",
        "query_text": "bounded query",
        "scope": {"mode": "descendants", "path": "system.blueprints", "max_depth": 3.0},
        "cell_kinds": ["documentation"],
        "source_types": ["docs"],
        "metadata_filter": {},
        "limit": 1.0,
        "retrieval_strategy": "keyword",
    }
    assert trace.provenance_by_rpc["SearchCells"] == ["sdk:brain_client:search_cells"]
    for prohibited in ("capability", "cells_only", "scope_policy"):
        assert prohibited not in trace.by_rpc["SearchCells"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payloads", "codes"),
    (
        ((_cell_payload(),), ("missing_summary",)),
        ((_summary_payload(), _summary_payload()), ("duplicate_summary",)),
        ((_summary_payload(), _cell_payload()), ("cell_after_summary",)),
        (({"kind": "unknown"}, _summary_payload()), ("unknown_or_invalid_item",)),
        ((_cell_payload(), _summary_payload("gate_off")), ("cells_with_gate_off",)),
        (
            (_cell_payload("cell-1"), _cell_payload("cell-2"), _summary_payload()),
            ("server_over_limit",),
        ),
    ),
)
async def test_decode_state_matrix(
    payloads: tuple[ContextUnitPayload, ...],
    codes: tuple[str, ...],
) -> None:
    with pytest.raises(SearchCellsProtocolError) as exc_info:
        await decode_search_cells(_stream(*payloads), limit=1)

    assert exc_info.value.codes == codes


@pytest.mark.asyncio
async def test_gate_off_is_typed_and_requires_explicit_handling() -> None:
    result = await decode_search_cells(_stream(_summary_payload("gate_off")), limit=10)

    assert result.cells == ()
    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        result.require_applied()


@pytest.mark.asyncio
async def test_decoder_consumes_stream_to_eof_after_protocol_error() -> None:
    consumed: list[str] = []

    async def stream() -> AsyncIterator[ContextUnit]:
        for cell_id in ("cell-1", "cell-2"):
            consumed.append(cell_id)
            yield ContextUnit(payload=_cell_payload(cell_id))
        consumed.append("summary")
        yield ContextUnit(payload=_summary_payload())

    with pytest.raises(SearchCellsProtocolError):
        await decode_search_cells(stream(), limit=1)

    assert consumed == ["cell-1", "cell-2", "summary"]
