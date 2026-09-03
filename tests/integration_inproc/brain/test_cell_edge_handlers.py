"""CellEdge handler contracts through the authenticated Brain RPC seam."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.main import CellEdgesConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

PLATFORM_SECRET = "handler-context-test-secret"


class DeterministicEmbedder:
    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


@pytest.fixture
def brain_handler_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        cell_edges=CellEdgesConfig(enabled=True),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="handler-context-v1"),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def make_service(store: SqliteBrainStore) -> BrainService:
    return BrainService(storage=store, embedder=DeterministicEmbedder())


@asynccontextmanager
async def serve_brain(service: BrainService, config: BrainConfig) -> AsyncGenerator[str, None]:
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


def make_client(host: str, *permissions: str, tenant_id: str = "tenant-a", user_id: str | None = None) -> BrainClient:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="handler-context-inproc",
    )
    return BrainClient(
        host=host,
        token=token,
        tenant_id=tenant_id,
        auth_backend=HmacBackend("platform", project_secret=PLATFORM_SECRET),
    )


def make_metadata(*permissions: str) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=("tenant-a",),
        user_id=None,
        agent_id="handler-context-inproc",
    )
    return HmacBackend("platform", project_secret=PLATFORM_SECRET).create_grpc_metadata(token)


def create_request(*, tenant_id: str, source_id: UUID, target_id: UUID) -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id=tenant_id,
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                evidence_refs=(),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )


@pytest.mark.asyncio
async def test_cell_edge_client_persists_current_revision_and_traverses(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "edges.sqlite3"), vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    for cell_id in (source_id, target_id):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=str(cell_id),
            cell_kind="concept",
            content="authenticated endpoint",
            source_type="test",
            scope_path="tenant_a.edges",
        )

    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.BRAIN_WRITE, Permissions.BRAIN_READ) as client:
            created = await client.create_cell_edges(
                create_request(tenant_id="tenant-a", source_id=source_id, target_id=target_id)
            )
            edge = created.items[0].edge
            assert edge is not None
            revised = await client.revise_cell_edges(
                ReviseCellEdgesInput(
                    tenant_id="tenant-a",
                    mutations=(
                        ReviseCellEdgeMutation(
                            command_id=uuid4(),
                            edge_id=edge.edge_id,
                            expected_revision_id=edge.revision_id,
                            weight=0.75,
                            evidence_refs=(),
                            review=CellEdgeReviewInput(review_state="not_required"),
                        ),
                    ),
                )
            )
            revised_edge = revised.items[0].edge
            assert revised_edge is not None
            traversal = await client.traverse_cell_graph(
                TraverseCellGraphInput(
                    tenant_id="tenant-a",
                    entrypoint_ids=(source_id,),
                    relations=(CellRelation.SUPPORTS,),
                    scope=SearchScope(mode="tenant"),
                    max_hops=1,
                    limit=1,
                )
            )

    assert revised.items[0].status == "revised"
    assert len(traversal.edges) == 1
    traversal_edge = traversal.edges[0]
    assert traversal_edge.target_cell_id == target_id
    assert traversal_edge.revision_id == revised_edge.revision_id
    assert traversal_edge.revision_id != edge.revision_id
    assert traversal_edge.weight == revised_edge.weight == 0.75


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ("create", "revise", "traverse"))
async def test_cell_edge_client_rejects_tenant_spoof_without_mutation(
    tmp_path: Path, brain_handler_config: BrainConfig, operation: str
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "tenant.sqlite3"), vector_dim=8)
    source_id, target_id = uuid4(), uuid4()
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.BRAIN_WRITE, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                if operation == "create":
                    await client.create_cell_edges(
                        create_request(tenant_id="tenant-b", source_id=source_id, target_id=target_id)
                    )
                elif operation == "revise":
                    await client.revise_cell_edges(
                        ReviseCellEdgesInput(
                            tenant_id="tenant-b",
                            mutations=(
                                ReviseCellEdgeMutation(
                                    command_id=uuid4(),
                                    edge_id=uuid4(),
                                    expected_revision_id=uuid4(),
                                    weight=0.5,
                                    evidence_refs=(),
                                    review=CellEdgeReviewInput(review_state="not_required"),
                                ),
                            ),
                        )
                    )
                else:
                    await client.traverse_cell_graph(
                        TraverseCellGraphInput(
                            tenant_id="tenant-b",
                            entrypoint_ids=(source_id,),
                            scope=SearchScope(mode="tenant"),
                            max_hops=1,
                            limit=1,
                        )
                    )

    assert await store.query_cells(tenant_id="tenant-a") == []
    assert await store.query_cells(tenant_id="tenant-b") == []


@pytest.mark.asyncio
async def test_cell_edge_generated_stub_rejects_malformed_payload_before_mutation(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "malformed.sqlite3"), vector_dim=8)
    async with serve_brain(make_service(store), brain_handler_config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            metadata = make_metadata(Permissions.BRAIN_WRITE)
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.CreateCellEdges(ContextUnit(payload={}).to_protobuf(contextunit_pb2), metadata=metadata)
        finally:
            await channel.close()

    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert await store.query_cells(tenant_id="tenant-a") == []
