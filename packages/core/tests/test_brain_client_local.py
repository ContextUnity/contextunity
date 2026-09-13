"""BrainClient local signing, fail-closed auth, and knowledge RPC seams."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator

import grpc
import pytest
from contextunity.core import ContextToken, contextunit_pb2
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.clients.brain.transport import BrainGrpcTransport
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.search_cells import (
    SearchCellsMetadataFilter,
    SearchScope,
)
from contextunity.core.signing import (
    HmacBackend,
    SessionTokenBackend,
    reset_signing_backend,
    set_signing_backend,
)
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

pytestmark = pytest.mark.unit

_SESSION_VALUE = "shield-session"


class _FakeChannel:
    """Typed external transport fake driven through the generated Brain stub."""

    def __init__(
        self,
        *,
        get_cell_not_found: bool = False,
        search_items: tuple[ContextUnitPayload, ...] = (),
    ) -> None:
        self.get_cell_not_found = get_cell_not_found
        self.search_items = search_items
        self.search_requests: list[JsonDict] = []
        self.last_metadata: GrpcMetadata | None = None
        self.call_metadata: list[GrpcMetadata | None] = []
        self.close_calls = 0

    async def close(self) -> None:
        self.close_calls += 1

    def unary_unary(
        self,
        method: str,
        **_: object,
    ) -> Callable[..., Awaitable[contextunit_pb2.ContextUnit]]:
        if method.endswith("/GetCell"):
            return self._get_cell
        return self._unsupported_unary

    def unary_stream(
        self,
        method: str,
        **_: object,
    ) -> Callable[..., AsyncIterator[contextunit_pb2.ContextUnit]]:
        if method.endswith("/SearchCells"):
            return self._search_cells
        return self._unsupported_stream

    async def _get_cell(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> contextunit_pb2.ContextUnit:
        _ = request
        self.last_metadata = metadata
        self.call_metadata.append(metadata)
        if self.get_cell_not_found:
            raise _NotFound()
        raise AssertionError("unexpected Brain unary RPC")

    async def _unsupported_unary(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> contextunit_pb2.ContextUnit:
        _ = (request, metadata)
        raise AssertionError("unexpected Brain unary RPC")

    async def _search_cells(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        _ = metadata
        payload = ContextUnit.from_protobuf(request).payload
        if not is_json_dict(payload):
            raise TypeError("SearchCells request payload must be a JSON object")
        self.search_requests.append(dict(payload))
        if not self.search_items:
            raise AssertionError("SearchCells response was not configured")
        for item in self.search_items:
            yield ContextUnit(payload=item).to_protobuf(contextunit_pb2)

    async def _unsupported_stream(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        _ = (request, metadata)
        raise AssertionError("unexpected Brain streaming RPC")
        yield contextunit_pb2.ContextUnit()


class _NotFound(grpc.RpcError):
    def code(self) -> grpc.StatusCode:
        return grpc.StatusCode.NOT_FOUND


def _install_channel(monkeypatch: pytest.MonkeyPatch, channel: _FakeChannel) -> None:
    def create_channel(
        target: str,
        config: object | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> _FakeChannel:
        _ = (target, config, tls_server_name_override)
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_channel)


def _worker_token() -> ContextToken:
    return ContextToken(
        token_id="worker-brain",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )


def _authorization_value(metadata: GrpcMetadata | None) -> str:
    if metadata is None:
        raise TypeError("authorization metadata must be present")
    value = metadata[0][1]
    if not isinstance(value, str):
        raise TypeError("authorization metadata must be a string")
    return value


def _signed_header_prefix(backend: HmacBackend) -> str:
    return "Bearer " + backend.active_kid + "."


def _session_header() -> str:
    return "Bearer " + _SESSION_VALUE


@pytest.fixture(autouse=True)
def reset_core_config() -> Iterator[None]:
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import reset_core_config

    reset_auth_context()
    reset_core_config()
    reset_signing_backend()
    yield
    reset_auth_context()
    reset_signing_backend()
    reset_core_config()


@pytest.mark.asyncio
async def test_brain_client_explicit_backend_isolated_from_process_global(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    global_backend = HmacBackend("global-project", "global-secret")
    worker_backend = HmacBackend("worker-project", "worker-secret")
    set_signing_backend(global_backend)
    channel = _FakeChannel(get_cell_not_found=True)
    _install_channel(monkeypatch, channel)
    client = BrainClient(
        host="brain:50051",
        token=_worker_token(),
        auth_backend=worker_backend,
    )

    assert await client.get_cell(cell_id="missing", tenant_id="tenant-a") is None
    bearer = _authorization_value(channel.last_metadata)
    assert bearer.startswith(_signed_header_prefix(worker_backend))
    assert global_backend.verify(bearer.removeprefix("Bearer ")) is None


@pytest.mark.asyncio
async def test_explicit_token_does_not_forward_mismatched_ambient_auth_context(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    from contextunity.core.authz.context import VerifiedAuthContext, set_auth_context
    from contextunity.core.token_utils.grpc import create_grpc_metadata_with_token

    ambient_backend = HmacBackend("ambient-project", "ambient-secret")
    explicit_backend = HmacBackend("explicit-project", "explicit-secret")
    ambient_token = ContextToken(
        token_id="ambient",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )
    explicit_token = ContextToken(
        token_id="explicit",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )
    ambient_header = _authorization_value(
        create_grpc_metadata_with_token(
            ambient_token,
            backend=ambient_backend,
        )
    )
    ambient_bearer = ambient_header.removeprefix("Bearer ")
    set_auth_context(VerifiedAuthContext.from_token(ambient_token, ambient_bearer))
    channel = _FakeChannel(get_cell_not_found=True)
    _install_channel(monkeypatch, channel)
    client = BrainClient(
        host="brain:50051",
        token=explicit_token,
        auth_backend=explicit_backend,
    )

    assert await client.get_cell(cell_id="missing", tenant_id="tenant-a") is None
    bearer = _authorization_value(channel.last_metadata)
    assert bearer.startswith(_signed_header_prefix(explicit_backend))
    assert bearer != "Bearer " + ambient_bearer


@pytest.mark.asyncio
async def test_brain_client_accepts_explicit_service_session_without_nested_token(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    backend = SessionTokenBackend(
        project_id="sample",
        session_token=_SESSION_VALUE,
        kid="sample:session-v1",
        expires_at=4_102_444_800.0,
        shield_url="shield:50054",
    )
    channel = _FakeChannel(get_cell_not_found=True)
    _install_channel(monkeypatch, channel)
    client = BrainClient(host="brain:50051", auth_backend=backend)

    assert await client.get_cell(cell_id="missing", tenant_id="tenant-a") is None
    assert channel.last_metadata == (("authorization", _session_header()),)


@pytest.mark.asyncio
async def test_brain_client_without_token_or_backend_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    _install_channel(monkeypatch, _FakeChannel(get_cell_not_found=True))
    client = BrainClient(host="brain:50051")

    with pytest.raises(PermissionError, match="no ContextToken or client-owned AuthBackend"):
        await client.get_cell(cell_id="missing", tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_get_cell_returns_none_for_not_found_rpc(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    _install_channel(monkeypatch, _FakeChannel(get_cell_not_found=True))
    client = BrainClient(
        host="brain:50051",
        token=_worker_token(),
        auth_backend=HmacBackend("worker-project", "worker-secret"),
    )

    assert await client.get_cell(cell_id="missing", tenant_id="_doc") is None


@pytest.mark.asyncio
async def test_brain_client_close_closes_external_channel_once(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    channel = _FakeChannel()
    _install_channel(monkeypatch, channel)
    client = BrainClient(
        host="brain:50051",
        token=_worker_token(),
        auth_backend=HmacBackend("worker-project", "worker-secret"),
    )

    await client.close()

    assert channel.close_calls == 1


@pytest.mark.asyncio
async def test_borrowed_brain_clients_share_transport_without_sharing_auth(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    backend_a = HmacBackend("worker-a", "secret-a")
    backend_b = HmacBackend("worker-b", "secret-b")
    token_a = ContextToken(
        token_id="worker-a",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )
    token_b = ContextToken(
        token_id="worker-b",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )
    channel = _FakeChannel(get_cell_not_found=True)
    _install_channel(monkeypatch, channel)
    transport = BrainGrpcTransport("brain:50051")
    client_a = BrainClient(
        token=token_a,
        tenant_id="tenant-a",
        auth_backend=backend_a,
        _transport=transport,
    )
    client_b = BrainClient(
        token=token_b,
        tenant_id="tenant-a",
        auth_backend=backend_b,
        _transport=transport,
    )

    assert await client_a.get_cell(cell_id="missing", tenant_id="tenant-a") is None
    assert await client_b.get_cell(cell_id="missing", tenant_id="tenant-a") is None

    authorization_a = _authorization_value(channel.call_metadata[0])
    authorization_b = _authorization_value(channel.call_metadata[1])
    assert authorization_a.startswith(_signed_header_prefix(backend_a))
    assert authorization_b.startswith(_signed_header_prefix(backend_b))
    assert authorization_a != authorization_b

    await client_a.close()
    assert channel.close_calls == 0
    await transport.close()
    await transport.close()
    assert channel.close_calls == 1


@pytest.mark.asyncio
async def test_search_cells_forwards_only_canonical_request_and_decodes_summary(
    monkeypatch: pytest.MonkeyPatch,
    reset_core_config: None,
) -> None:
    _ = reset_core_config
    summary: ContextUnitPayload = {
        "kind": "summary",
        "summary": {
            "decision": "applied",
            "effective_scope": {
                "mode": "descendants",
                "path": "system.blueprints",
                "max_depth": 3.0,
            },
        },
    }
    cell: ContextUnitPayload = {
        "kind": "cell",
        "cell": {
            "id": "cell-1",
            "tenant_id": "_doc",
            "cell_kind": "documentation",
            "content": "The architecture uses ContextUnit envelopes.",
            "score": 0.95,
            "source_type": "documentation",
            "scope_path": "system.blueprints",
        },
    }
    channel = _FakeChannel(search_items=(cell, summary))
    _install_channel(monkeypatch, channel)
    client = BrainClient(
        host="brain:50051",
        token=_worker_token(),
        auth_backend=HmacBackend("worker-project", "worker-secret"),
    )

    result = await client.search_cells(
        query_text="architecture",
        tenant_id="_doc",
        scope=SearchScope(
            mode="descendants",
            path="system.blueprints",
            max_depth=3,
        ),
        cell_kinds=("documentation",),
        metadata_filter=SearchCellsMetadataFilter(service="contextunity.docs"),
    )

    assert result.cells[0].id == "cell-1"
    assert result.cells[0].content == "The architecture uses ContextUnit envelopes."
    assert result.summary.decision == "applied"
    assert channel.search_requests == [
        {
            "tenant_id": "_doc",
            "query_text": "architecture",
            "scope": {
                "mode": "descendants",
                "path": "system.blueprints",
                "max_depth": 3,
            },
            "cell_kinds": ["documentation"],
            "source_types": [],
            "metadata_filter": {"service": "contextunity.docs"},
            "limit": 10.0,
            "retrieval_strategy": "semantic",
        }
    ]
