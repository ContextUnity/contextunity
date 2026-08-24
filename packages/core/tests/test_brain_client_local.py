"""Tests for BrainClient host resolution priority.

Verifies the behavior chain: explicit host= > env CU_BRAIN_GRPC_URL > default localhost:50051.
Does NOT test gRPC channel wiring (that's an implementation detail).
"""

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import grpc
import pytest
from contextunity.core import ContextToken
from contextunity.core.signing import (
    HmacBackend,
    SessionTokenBackend,
    reset_signing_backend,
    set_signing_backend,
)


@pytest.fixture(autouse=True)
def _reset_core_config() -> Iterator[None]:
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import reset_core_config

    reset_auth_context()
    reset_core_config()
    reset_signing_backend()
    yield
    reset_auth_context()
    reset_signing_backend()
    reset_core_config()


@pytest.mark.parametrize(
    ("env_url", "explicit_host", "expected_host"),
    [
        (None, None, "localhost:50051"),
        ("brain.example.com:50051", None, "brain.example.com:50051"),
        ("config-host:50051", "explicit-host:50051", "explicit-host:50051"),
    ],
    ids=["default", "env-override", "explicit-wins-over-env"],
)
def test_brain_client_host_resolution(monkeypatch, env_url, explicit_host, expected_host):
    """Host resolution: explicit > env > default."""
    # Isolate from a running Compose mesh: Redis discovery must not override defaults.
    monkeypatch.setenv("REDIS_ENABLED", "false")
    monkeypatch.delenv("CU_BRAIN_GRPC_URL", raising=False)
    monkeypatch.delenv("BRAIN_URL", raising=False)
    if env_url:
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", env_url)

    with patch("contextunity.core.grpc_utils.create_channel", return_value=MagicMock()):
        from contextunity.core.sdk.clients.brain.base import BrainClientBase

        kwargs = {"host": explicit_host} if explicit_host else {}
        client = BrainClientBase(**kwargs)
        assert client.host == expected_host


def test_brain_client_explicit_backend_isolated_from_process_global() -> None:
    """An autonomous client must sign with its own service backend."""
    global_backend = HmacBackend("global-project", "global-secret")
    worker_backend = HmacBackend("worker-project", "worker-secret")
    set_signing_backend(global_backend)
    token = ContextToken(
        token_id="worker-brain",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )

    with patch("contextunity.core.grpc_utils.create_channel", return_value=MagicMock()):
        from contextunity.core.sdk.clients.brain.base import BrainClientBase

        client = BrainClientBase(
            host="brain:50051",
            token=token,
            auth_backend=worker_backend,
        )

    bearer = client._get_metadata()[0][1]
    assert bearer.startswith("Bearer worker-project:hmac-001.")
    assert global_backend.verify(bearer.removeprefix("Bearer ")) is None


def test_explicit_token_does_not_forward_mismatched_ambient_auth_context() -> None:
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
    ambient_bearer = create_grpc_metadata_with_token(
        ambient_token,
        backend=ambient_backend,
    )[0][1].removeprefix("Bearer ")
    set_auth_context(VerifiedAuthContext.from_token(ambient_token, ambient_bearer))

    with patch("contextunity.core.grpc_utils.create_channel", return_value=MagicMock()):
        from contextunity.core.sdk.clients.brain.base import BrainClientBase

        client = BrainClientBase(
            host="brain:50051",
            token=explicit_token,
            auth_backend=explicit_backend,
        )

    bearer = client._get_metadata()[0][1]
    assert bearer.startswith("Bearer explicit-project:hmac-001.")
    assert bearer != f"Bearer {ambient_bearer}"


def test_brain_client_accepts_explicit_service_session_without_nested_token() -> None:
    """Autonomous service sessions provide their own complete bearer metadata."""
    backend = SessionTokenBackend(
        project_id="sample",
        session_token="shield-session",
        kid="sample:session-v1",
        expires_at=4_102_444_800.0,
        shield_url="shield:50054",
    )

    with patch("contextunity.core.grpc_utils.create_channel", return_value=MagicMock()):
        from contextunity.core.sdk.clients.brain.base import BrainClientBase

        client = BrainClientBase(
            host="brain:50051",
            auth_backend=backend,
        )

    assert client._get_metadata() == (("authorization", "Bearer shield-session"),)


def test_brain_client_without_token_or_backend_fails_closed() -> None:
    with patch("contextunity.core.grpc_utils.create_channel", return_value=MagicMock()):
        from contextunity.core.sdk.clients.brain.base import BrainClientBase

        client = BrainClientBase(host="brain:50051")

    with pytest.raises(PermissionError, match="no ContextToken or client-owned AuthBackend"):
        client._get_metadata()


@pytest.mark.asyncio
async def test_get_cell_returns_none_for_not_found_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin
    from contextunity.core.sdk.contextunit import ContextUnit

    class _NotFound(grpc.RpcError):
        def code(self) -> grpc.StatusCode:
            return grpc.StatusCode.NOT_FOUND

    class _Stub:
        async def GetCell(self, _request: object, *, metadata: object) -> object:
            del metadata
            raise _NotFound()

    client = KnowledgeMixin()
    client._stub = _Stub()
    client._cu_pb2 = object()
    client._get_metadata = lambda: ()
    monkeypatch.setattr(ContextUnit, "to_protobuf", lambda _self, _pb2: object())

    assert await client.get_cell(cell_id="missing", tenant_id="_doc") is None


@pytest.mark.asyncio
async def test_search_cells_forwards_only_canonical_request_and_decodes_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core import contextunit_pb2
    from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin
    from contextunity.core.sdk.contextunit import ContextUnit
    from contextunity.core.search_cells import (
        SearchCellsMetadataFilter,
        SearchScope,
    )

    captured: dict[str, object] = {}

    response_pb = ContextUnit(
        payload={
            "kind": "summary",
            "summary": {
                "decision": "applied",
                "effective_scope": {
                    "mode": "descendants",
                    "path": "system.blueprints",
                    "max_depth": 3,
                },
            },
        }
    ).to_protobuf(contextunit_pb2)

    class _Stub:
        async def SearchCells(self, _request: object, *, metadata: object):
            del metadata
            yield response_pb

    def encode(unit: ContextUnit, _pb2: object) -> object:
        captured.update(unit.payload)
        return object()

    client = KnowledgeMixin()
    client._stub = _Stub()
    client._cu_pb2 = contextunit_pb2
    client._get_metadata = lambda: ()
    monkeypatch.setattr(ContextUnit, "to_protobuf", encode)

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

    assert result.cells == ()
    assert result.summary.decision == "applied"
    assert captured == {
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
        "limit": 10,
    }


@pytest.mark.asyncio
async def test_search_cells_returns_typed_gate_off_result() -> None:
    from contextunity.core import contextunit_pb2
    from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin
    from contextunity.core.sdk.contextunit import ContextUnit
    from contextunity.core.search_cells import SearchCellsGateOffError, SearchScope

    class _Stub:
        async def SearchCells(self, _request: object, *, metadata: object):
            del metadata
            yield ContextUnit(
                payload={
                    "kind": "summary",
                    "summary": {"decision": "gate_off"},
                }
            ).to_protobuf(contextunit_pb2)

    client = KnowledgeMixin()
    client._stub = _Stub()
    client._cu_pb2 = contextunit_pb2
    client._get_metadata = lambda: ()

    result = await client.search_cells(
        query_text="architecture",
        tenant_id="tenant-a",
        scope=SearchScope(mode="tenant"),
    )

    with pytest.raises(SearchCellsGateOffError):
        result.require_applied()


@pytest.mark.asyncio
async def test_query_synapses_preserves_nullable_wire_fields() -> None:
    from contextunity.core import contextunit_pb2
    from contextunity.core.sdk.clients.brain.synapses import SynapseMixin
    from contextunity.core.sdk.contextunit import ContextUnit

    class _Stub:
        async def QuerySynapses(self, _request: object, *, metadata: object):
            del metadata
            yield ContextUnit(
                payload={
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
            ).to_protobuf(contextunit_pb2)

    client = SynapseMixin()
    client._stub = _Stub()
    client._cu_pb2 = contextunit_pb2
    client._get_metadata = lambda: ()

    record = (await client.query_synapses(min_q=0.0))[0]
    for field in (
        "graph_name",
        "graph_run_id",
        "node_id",
        "node_name",
        "action_data_ref",
        "context_summary",
        "thought_trace_ref",
        "content_hash",
        "client_id",
        "fault_class",
        "scope_path",
    ):
        assert record.get(field) is None


def test_legacy_search_cells_policy_facade_is_removed() -> None:
    from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin

    assert not hasattr(KnowledgeMixin, "search_cells_with_policy")


pytestmark = pytest.mark.unit
