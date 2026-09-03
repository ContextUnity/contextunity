"""GetTraces SDK limit bounds before Brain transport."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator

import pytest
from contextunity.core import ContextToken, contextunit_pb2
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.clients.brain.traces import GET_TRACES_MAX_LIMIT
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.types import JsonDict, is_json_dict

pytestmark = pytest.mark.unit


class _GetTracesChannel:
    def __init__(self) -> None:
        self.requests: list[JsonDict] = []
        self.close_count = 0

    async def close(self) -> None:
        self.close_count += 1

    def unary_unary(
        self,
        method: str,
        **_: object,
    ) -> Callable[..., Awaitable[contextunit_pb2.ContextUnit]]:
        del method

        async def _unsupported(
            request: contextunit_pb2.ContextUnit,
            *,
            metadata: GrpcMetadata | None = None,
        ) -> contextunit_pb2.ContextUnit:
            _ = (request, metadata)
            raise AssertionError("unexpected Brain unary RPC")

        return _unsupported

    def unary_stream(
        self,
        method: str,
        **_: object,
    ) -> Callable[..., AsyncIterator[contextunit_pb2.ContextUnit]]:
        if method.endswith("/GetTraces"):
            return self._get_traces
        return self._unused_stream

    async def _unused_stream(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        _ = (request, metadata)
        raise AssertionError("unexpected Brain streaming RPC")
        yield contextunit_pb2.ContextUnit()

    async def _get_traces(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        _ = metadata
        payload = ContextUnit.from_protobuf(request).payload
        if not is_json_dict(payload):
            raise TypeError("GetTraces request payload must be a JSON object")
        self.requests.append(dict(payload))
        yield ContextUnit(
            payload={
                "id": "trace-1",
                "agent_id": "agent-a",
                "graph_name": "graph-a",
                "session_id": "sess-1",
                "user_id": "user-a",
                "tool_calls": [],
                "token_usage": {},
                "timing_ms": 1,
                "security_flags": {},
                "metadata": {},
                "provenance": [],
                "graph_run_id": "",
                "payload_digest": "",
                "terminal_status": "",
                "terminal_reason": "",
                "trace_schema_version": "v1",
                "prompt_evidence": [],
                "steps": [],
                "created_at": "2026-01-01T00:00:00+00:00",
            }
        ).to_protobuf(contextunit_pb2)


@pytest.fixture(autouse=True)
def reset_core_config() -> Iterator[None]:
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import reset_core_config as reset_shared

    reset_shared()
    reset_auth_context()
    yield
    reset_shared()
    reset_auth_context()


def _install_channel(monkeypatch: pytest.MonkeyPatch, channel: _GetTracesChannel) -> None:
    def create_channel(
        target: str,
        config: object | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> _GetTracesChannel:
        _ = (target, config, tls_server_name_override)
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_channel)


def _client(monkeypatch: pytest.MonkeyPatch, channel: _GetTracesChannel) -> BrainClient:
    _install_channel(monkeypatch, channel)
    return BrainClient(
        host="brain:50051",
        token=ContextToken(
            token_id="worker-brain",
            permissions=("trace:read",),
            allowed_tenants=("tenant-a",),
            user_id="user-a",
        ),
        auth_backend=HmacBackend("worker-project", "worker-secret"),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, -1, GET_TRACES_MAX_LIMIT + 1])
async def test_get_traces_rejects_unbounded_limits_before_rpc(
    monkeypatch: pytest.MonkeyPatch,
    limit: int,
) -> None:
    channel = _GetTracesChannel()
    client = _client(monkeypatch, channel)
    async with client:
        with pytest.raises(ValueError, match="get_traces limit"):
            await client.get_traces(tenant_id="tenant-a", user_id="user-a", limit=limit)
        assert channel.requests == []
    assert channel.close_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [20, GET_TRACES_MAX_LIMIT])
async def test_get_traces_forwards_valid_limits(
    monkeypatch: pytest.MonkeyPatch,
    limit: int,
) -> None:
    channel = _GetTracesChannel()
    client = _client(monkeypatch, channel)
    async with client:
        rows = await client.get_traces(tenant_id="tenant-a", user_id="user-a", limit=limit)
        assert len(rows) == 1
        assert channel.requests[0]["limit"] == limit
    assert channel.close_count == 1
