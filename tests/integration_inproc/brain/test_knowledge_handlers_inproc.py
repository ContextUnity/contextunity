"""Real grpc.aio contracts for canonical knowledge handlers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import AsyncGenerator, Generator

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    SourceLifecycleConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.cell_source import CellSourceSubject
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.clients.brain import knowledge as knowledge_sdk
from contextunity.core.search_cells import (
    CellKind,
    CellVisibility,
    SearchCellsMetadataFilter,
    SearchCellsRequest,
    SearchScope,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from services.brain.tests.integration.knowledge_handlers_lifecycle_support import (
    SourceRevision,
    read_source_lifecycle,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_SECRET = "knowledge-handlers-inproc-platform-secret"


class _Embedder:
    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


def configuration() -> BrainConfig:
    return BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic", dimension=8, space_id="knowledge-handlers-test-v1"
        ),
        source_lifecycle=SourceLifecycleConfig(purge_enabled=True),
    )


@pytest.fixture
def config() -> Generator[BrainConfig, None, None]:
    active_config = configuration()
    set_core_config(active_config)
    try:
        yield active_config
    finally:
        reset_core_config()


@asynccontextmanager
async def _server(service: BrainService, config: BrainConfig) -> AsyncGenerator[str, None]:
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


def _service(store: SqliteBrainStore) -> BrainService:
    return BrainService(storage=store, embedder=_Embedder())


def _token(
    *permissions: str,
    tenant_id: str = "tenant-a",
    allowed_tenants: tuple[str, ...] | None = None,
    user_id: str | None = None,
    service_token_id: str | None = None,
    user_namespace: str = "default",
) -> ContextToken:
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(tenant_id,) if allowed_tenants is None else allowed_tenants,
        user_id=user_id,
        agent_id="knowledge-handlers-inproc",
        user_namespace=user_namespace,
    )
    if service_token_id is None:
        return token
    return replace(token, token_id=service_token_id)


def _client(
    host: str,
    *permissions: str,
    tenant_id: str = "tenant-a",
    user_id: str | None = None,
    service_token_id: str | None = None,
    user_namespace: str = "default",
) -> BrainClient:
    return BrainClient(
        host=host,
        token=_token(
            *permissions,
            tenant_id=tenant_id,
            user_id=user_id,
            service_token_id=service_token_id,
            user_namespace=user_namespace,
        ),
        tenant_id=tenant_id,
        auth_backend=HmacBackend("platform", project_secret=_PLATFORM_SECRET),
    )


def _source_command(
    *,
    tenant_id: str = "tenant-a",
    expected_revision_id: str | None = None,
) -> dict[str, object]:
    return {
        "schema": "contextunity.cell-source-command/v1",
        "operation_id": "44444444-4444-4444-8444-444444444444",
        "subject": {"tenant_id": tenant_id, "user_id": None},
        "expected_revision_id": expected_revision_id,
        "reactivate_deleted": False,
        "source": {
            "source_key": "document-1",
            "source_uri": "source://document-1",
            "kind": "knowledge",
        },
        "scope_path": "tenant_a.documents",
        "visibility": "tenant",
        "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
        "records": [
            {
                "record_key": "root",
                "search_text": "bounded document",
                "title": "test.md",
                "payload": {"filename": "test.md"},
            }
        ],
    }


# Public lifecycle harness exports used by the split transport contract module.
client = _client
server = _server
service = _service
source_command = _source_command


def grpc_metadata(*permissions: str):
    return HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(_token(*permissions))


@pytest.mark.asyncio
async def test_upsert_rejects_corrupt_persisted_projection(tmp_path: Path, config: BrainConfig) -> None:
    class CorruptProjectionStore(SqliteBrainStore):
        async def upsert_cell(
            self,
            *,
            tenant_id: str,
            cell_kind: CellKind,
            content: str,
            metadata: JsonDict | None = None,
            cell_id: str | None = None,
            user_id: str | None = None,
            scope_path: str | None = None,
            content_hash: str | None = None,
            source_type: str | None = None,
            source_ref: str | None = None,
            confidence: float = 0.5,
            visibility: CellVisibility = "tenant",
        ) -> JsonDict:
            result = await super().upsert_cell(
                tenant_id=tenant_id,
                cell_kind=cell_kind,
                content=content,
                metadata=metadata,
                cell_id=cell_id,
                user_id=user_id,
                scope_path=scope_path,
                content_hash=content_hash,
                source_type=source_type,
                source_ref=source_ref,
                confidence=confidence,
                visibility=visibility,
            )
            result["cell_kind"] = "corrupt"
            return result

    store = CorruptProjectionStore(db_path=str(tmp_path / "upsert.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.UpsertCell(
                    ContextUnit(
                        payload={
                            "tenant_id": "tenant-a",
                            "cell_kind": "fact",
                            "content": "A bounded fact",
                            "visibility": "tenant",
                        }
                    ).to_protobuf(contextunit_pb2),
                    metadata=HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(
                        _token(Permissions.BRAIN_WRITE)
                    ),
                )
        finally:
            await channel.close()

    assert error.value.code() is grpc.StatusCode.INTERNAL
    assert len(await store.query_cells(tenant_id="tenant-a")) == 1


@pytest.mark.asyncio
async def test_query_validates_complete_page_before_first_streamed_message(tmp_path: Path, config: BrainConfig) -> None:
    class CorruptPageStore(SqliteBrainStore):
        async def query_cells(
            self,
            *,
            tenant_id: str,
            query_text: str | None = None,
            cell_kind: str | None = None,
            source_type: str | None = None,
            scope_path: str | None = None,
            metadata_filter: JsonDict | None = None,
            limit: int = 10,
            offset: int = 0,
            user_id: str | None = None,
            subject: CellSourceSubject | None = None,
        ) -> list[JsonDict]:
            rows = await super().query_cells(
                tenant_id=tenant_id,
                query_text=query_text,
                cell_kind=cell_kind,
                source_type=source_type,
                scope_path=scope_path,
                metadata_filter=metadata_filter,
                limit=limit,
                offset=offset,
                user_id=user_id,
                subject=subject,
            )
            return [*rows, {"id": "corrupt", "cell_kind": "not-a-cell-kind"}]

    store = CorruptPageStore(db_path=str(tmp_path / "query.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_id="query-1", cell_kind="fact", content="query result")
    received: list[contextunit_pb2.ContextUnit] = []
    async with _server(_service(store), config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                async for response in stub.QueryCells(
                    ContextUnit(payload={"tenant_id": "tenant-a"}).to_protobuf(contextunit_pb2),
                    metadata=HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(
                        _token(Permissions.BRAIN_READ)
                    ),
                ):
                    received.append(response)
        finally:
            await channel.close()

    assert error.value.code() is grpc.StatusCode.INTERNAL
    assert received == []


@pytest.mark.asyncio
async def test_query_cells_exact_subject_is_independent_of_requester_visibility(
    tmp_path: Path,
    config: BrainConfig,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "subject-query.sqlite3"), vector_dim=8)
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="owner-null",
        cell_kind="fact",
        content="tenant owned cell",
        visibility="tenant",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="owner-a-tenant",
        user_id="user-a",
        cell_kind="fact",
        content="owner tenant-visible cell",
        visibility="tenant",
    )
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="owner-a-private",
        user_id="user-a",
        cell_kind="fact",
        content="owner private cell",
        visibility="private",
    )

    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_READ, user_id="user-a") as client:
            visible = await client.query_all_cells(
                tenant_id="tenant-a",
                user_id="user-a",
                page_size=1,
            )
            exact_user = await client.query_all_cells(
                tenant_id="tenant-a",
                user_id="user-a",
                subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
                page_size=1,
            )
            with pytest.raises(PlatformServiceError) as null_subject_denied:
                await client.query_all_cells(
                    user_id="user-a",
                    subject=CellSourceSubject(tenant_id="tenant-a", user_id=None),
                    page_size=1,
                )
            assert null_subject_denied.value.details["upstream_rpc"] == "QueryCells"
            with pytest.raises(PlatformServiceError) as user_denied:
                await client.query_cells(subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-b"))
            assert user_denied.value.details["upstream_rpc"] == "QueryCells"
            with pytest.raises(ValueError, match="subject tenant_id"):
                await client.query_cells(
                    tenant_id="tenant-a",
                    subject=CellSourceSubject(tenant_id="tenant-b", user_id=None),
                )
        async with _client(host, Permissions.BRAIN_READ) as service_reader:
            exact_null_owner = await service_reader.query_all_cells(
                user_id="platform",
                subject=CellSourceSubject(tenant_id="tenant-a", user_id=None),
                page_size=1,
            )
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as tenant_mismatch:
                async for _ in stub.QueryCells(
                    ContextUnit(
                        payload={
                            "tenant_id": "tenant-a",
                            "subject": {"tenant_id": "tenant-b", "user_id": None},
                        }
                    ).to_protobuf(contextunit_pb2),
                    metadata=grpc_metadata(Permissions.BRAIN_READ),
                ):
                    pass
        finally:
            await channel.close()

    assert {cell["id"] for cell in visible} == {"owner-null", "owner-a-tenant", "owner-a-private"}
    assert {cell["id"] for cell in exact_user} == {"owner-a-tenant", "owner-a-private"}
    assert [cell["id"] for cell in exact_null_owner] == ["owner-null"]
    assert tenant_mismatch.value.code() is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_ingest_parser_and_auth_reject_before_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "source.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host) as empty_permission_client:
            with pytest.raises(PlatformServiceError) as query_denied:
                await empty_permission_client.query_cells(tenant_id="tenant-a")
            assert query_denied.value.details["upstream_rpc"] == "QueryCells"
            assert "PERMISSION_DENIED" in query_denied.value.message
        async with _client(host, Permissions.BRAIN_READ) as read_only_client:
            with pytest.raises(PlatformServiceError) as ingest_denied:
                await read_only_client.ingest_document(command=_source_command())
            assert ingest_denied.value.details["upstream_rpc"] == "IngestDocument"
            assert "PERMISSION_DENIED" in ingest_denied.value.message
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as malformed:
                await stub.IngestDocument(
                    ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                    metadata=HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(
                        _token(Permissions.BRAIN_WRITE)
                    ),
                )
        finally:
            await channel.close()

    assert malformed.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_ingest_canonicalizes_tenant_and_preserves_source_provenance(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "source.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as client:
            result = await client.ingest_document(command=_source_command())
            with pytest.raises(PlatformServiceError) as spoof_denied:
                await client.ingest_document(command=_source_command(tenant_id="tenant-b"))
            assert spoof_denied.value.details["upstream_rpc"] == "IngestDocument"
            assert "PERMISSION_DENIED" in spoof_denied.value.message

    [cell] = await store.query_cells(tenant_id="tenant-a", scope_path="tenant_a.documents")
    snapshot = await store.read_immutable_source_revision(
        tenant_id="tenant-a",
        source_id=result.source_id,
        source_revision_id=result.revision_id,
    )
    assert result.record_count == 1
    assert result.previous_revision_id is None
    lifecycle = read_source_lifecycle(store, source_id=str(result.source_id), revision_id=str(result.revision_id))
    assert lifecycle.revision == SourceRevision("ingest", "created", "active", 1, None)
    assert snapshot.tenant_id == "tenant-a"
    assert snapshot.source_id == result.source_id
    assert snapshot.source_revision_id == result.revision_id
    assert snapshot.members[0].record_key == "root"
    assert snapshot.members[0].scope_path == "tenant_a.documents"
    assert cell["source_type"] == "manual"
    assert cell["source_ref"] == "document-1"
    assert cell["scope_path"] == "tenant_a.documents"
    assert await store.query_cells(tenant_id="tenant-b") == []


@pytest.mark.asyncio
async def test_upsert_canonical_hash_is_idempotent_and_readable(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "upsert.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as client:
            first = await client.upsert_cell(cell_kind="fact", content="stable fact")
            second = await client.upsert_cell(cell_kind="fact", content="stable fact")
    expected_hash = canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="manual"),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="fact",
        content="stable fact",
    )
    first_id = first["id"]
    assert isinstance(first_id, str)
    stored = await store.get_cell(tenant_id="tenant-a", cell_id=first_id)
    assert first_id == second["id"]
    assert first["content_hash"] == second["content_hash"] == expected_hash
    assert stored is not None
    assert stored["content_hash"] == expected_hash
    assert len(await store.query_cells(tenant_id="tenant-a")) == 1


@pytest.mark.asyncio
async def test_upsert_rejects_hash_assertion_before_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "hash.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError, match="content_hash assertion"):
                await client.upsert_cell(cell_kind="fact", content="uncommitted", content_hash="not-canonical")
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_upsert_rejects_forged_source_type_before_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "source-type.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError):
                await client.upsert_cell(cell_kind="fact", content="forged provenance", source_type="synthesis")
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_worker_upsert_owns_synthesis_identity_and_provenance(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "worker.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(
            host,
            Permissions.BRAIN_WRITE,
            service_token_id="worker-brain-service",
        ) as client:
            result = await client.upsert_cell(
                cell_kind="fact",
                content="worker synthesis",
                metadata={"fact_key": "worker-fact"},
                source_type="synthesis",
            )
    [stored] = await store.query_cells(tenant_id="tenant-a")
    expected_hash = canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="synthesis", fact_key="worker-fact"),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="fact",
        content="worker synthesis",
    )
    assert result["source_type"] == "synthesis"
    assert stored["source_type"] == "synthesis"
    metadata = stored["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["fact_key"] == "worker-fact"
    assert result["id"] == stored["id"]
    assert result["content_hash"] == stored["content_hash"] == expected_hash


@pytest.mark.asyncio
async def test_upsert_rejects_tenant_spoof_before_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "tenant.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError):
                await client.upsert_cell(cell_kind="fact", content="foreign tenant", tenant_id="tenant-b")
    assert await store.query_cells(tenant_id="tenant-a") == []
    assert await store.query_cells(tenant_id="tenant-b") == []


@pytest.mark.asyncio
async def test_upsert_rejects_user_spoof_before_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "user.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE, user_id="owner-a") as client:
            with pytest.raises(PlatformServiceError):
                await client.upsert_cell(cell_kind="fact", content="foreign user", user_id="owner-b")
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_test_tenant_rejects_personal_and_financial_content_before_mutation(
    tmp_path: Path, config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "test-tenant.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE, tenant_id="_test") as client:
            for content in ("Contact person@example.org", "card 4111 1111 1111 1111"):
                with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                    await client.upsert_cell(cell_kind="fact", content=content)
    assert await store.query_cells(tenant_id="_test") == []


@pytest.mark.asyncio
async def test_system_tenant_denies_non_platform_identity_and_persists_platform_state(
    tmp_path: Path, config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "system-tenant.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_WRITE, tenant_id="_system") as client:
            with pytest.raises(PlatformServiceError) as denied:
                await client.upsert_cell(
                    cell_kind="config",
                    content="non-platform state",
                )
            assert "PERMISSION_DENIED" in denied.value.message
            assert denied.value.details["upstream_service"] == "Brain"
            assert denied.value.details["upstream_rpc"] == "UpsertCell"
            assert denied.value.details["upstream_error_code"] == "SECURITY_ERROR"
        async with _client(
            host,
            Permissions.BRAIN_WRITE,
            tenant_id="_system",
            service_token_id="config-brain-service",
            user_namespace="system",
        ) as client:
            result = await client.upsert_cell(
                cell_kind="config",
                content="platform state",
                source_type="config",
            )
    [stored] = await store.query_cells(tenant_id="_system")
    assert stored["id"] == result["id"]
    assert stored["cell_kind"] == "config"
    assert stored["source_type"] == "config"
    assert stored["content"] == "platform state"


@pytest.mark.asyncio
async def test_query_rejects_read_permission_tenant_and_user_before_sqlite_read(
    tmp_path: Path, config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "query-denied.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", user_id="owner-a", cell_kind="fact", content="private")
    async with _server(_service(store), config) as host:
        async with _client(host) as denied:
            with pytest.raises(PlatformServiceError):
                await denied.query_cells()
        async with _client(host, Permissions.BRAIN_READ) as tenant_client:
            with pytest.raises(PlatformServiceError):
                await tenant_client.query_cells(tenant_id="tenant-b")
        async with _client(host, Permissions.BRAIN_READ, user_id="owner-b") as user_client:
            with pytest.raises(PlatformServiceError):
                await user_client.query_cells(user_id="owner-a")
    assert len(await store.query_cells(tenant_id="tenant-a", user_id="owner-a")) == 1


@pytest.mark.asyncio
async def test_empty_tenant_authority_denies_signed_client_read_and_mutation_before_sqlite(
    tmp_path: Path, config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "empty-tenant-authority.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="existing")

    async with _server(_service(store), config) as host:
        async with BrainClient(
            host=host,
            token=_token(
                Permissions.BRAIN_READ,
                Permissions.BRAIN_WRITE,
                allowed_tenants=(),
            ),
            tenant_id=None,
            auth_backend=HmacBackend("platform", project_secret=_PLATFORM_SECRET),
        ) as client:
            with pytest.raises(PlatformServiceError) as read_denied:
                await client.query_cells(tenant_id="tenant-a")
            with pytest.raises(PlatformServiceError) as mutation_denied:
                await client.upsert_cell(cell_kind="fact", content="must not persist", tenant_id="tenant-a")

    assert read_denied.value.details == {
        "upstream_error_code": "SECURITY_ERROR",
        "upstream_service": "Brain",
        "upstream_rpc": "QueryCells",
    }
    assert mutation_denied.value.details == {
        "upstream_error_code": "SECURITY_ERROR",
        "upstream_service": "Brain",
        "upstream_rpc": "UpsertCell",
    }
    assert [row["content"] for row in await store.query_cells(tenant_id="tenant-a")] == ["existing"]


@pytest.mark.asyncio
async def test_query_filters_and_paginates_real_stream(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "query-page.sqlite3"), vector_dim=8)
    for ordinal, content in enumerate(("match one", "match two", "other")):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=f"00000000-0000-4000-8000-00000000000{ordinal}",
            cell_kind="fact",
            content=content,
            scope_path="scope",
            metadata={"source_key": "page-fixture", "source_record_ordinal": ordinal},
        )
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_READ) as client:
            first_page = await client.query_cells(
                query_text="match",
                scope_path="scope",
                metadata_filter={"source_key": "page-fixture"},
                limit=1,
                offset=0,
            )
            second_page = await client.query_cells(
                query_text="match",
                scope_path="scope",
                metadata_filter={"source_key": "page-fixture"},
                limit=1,
                offset=1,
            )
    assert [row["content"] for row in first_page] == ["match one"]
    assert [row["content"] for row in second_page] == ["match two"]
    assert first_page[0]["id"] != second_page[0]["id"]


@pytest.mark.asyncio
async def test_search_emits_cells_followed_by_exactly_one_summary(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "search.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="searchable fact")
    async with _server(_service(store), config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            request = ContextUnit(
                payload={
                    "tenant_id": "tenant-a",
                    "query_text": "searchable",
                    "scope": {"mode": "tenant"},
                    "cell_kinds": [],
                    "source_types": [],
                    "metadata_filter": {},
                    "limit": 10,
                }
            ).to_protobuf(contextunit_pb2)
            responses = [
                ContextUnit.from_protobuf(response).payload
                async for response in stub.SearchCells(
                    request,
                    metadata=HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(
                        _token(Permissions.BRAIN_READ)
                    ),
                )
            ]
        finally:
            await channel.close()
    assert [response["kind"] for response in responses] == ["cell", "summary"]


@pytest.mark.asyncio
@pytest.mark.parametrize("drop_prefix", [False, True], ids=["canonical-prefix", "sensitivity-drop-prefix"])
async def test_search_sdk_filters_source_prefix_before_limit(
    tmp_path: Path, config: BrainConfig, monkeypatch: pytest.MonkeyPatch, drop_prefix: bool
) -> None:
    """Preserve service and literal source prefix through the SDK before limiting."""
    store = SqliteBrainStore(db_path=str(tmp_path / "search-prefix.sqlite3"), vector_dim=8)
    for ordinal, (service_name, source_key) in enumerate(
        (("brain", "other/first"), ("forge", "owned_%/other-service"), ("brain", "owned_%/target"))
    ):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=f"00000000-0000-4000-8000-00000000000{ordinal}",
            cell_kind="fact",
            content="prefix needle",
            scope_path="project.docs",
            metadata={"service": service_name, "source_key": source_key},
        )
    if drop_prefix:
        encode = knowledge_sdk.encode_search_cells_request

        def omit_source_prefix(request: SearchCellsRequest) -> ContextUnitPayload:
            payload = encode(request)
            metadata = payload["metadata_filter"]
            assert is_json_dict(metadata)
            metadata.pop("source_key_prefix", None)
            return payload

        monkeypatch.setattr(knowledge_sdk, "encode_search_cells_request", omit_source_prefix)
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_READ) as client:
            result = await client.search_cells(
                tenant_id="tenant-a",
                query_text="prefix needle",
                scope=SearchScope(mode="exact", path="project.docs"),
                metadata_filter=SearchCellsMetadataFilter(service="brain", source_key_prefix="owned_%/"),
                limit=1,
                retrieval_strategy="keyword",
            )
    assert result.summary.decision == "applied"
    assert len(result.cells) == 1
    if drop_prefix:
        with pytest.raises(AssertionError, match="source prefix must select before limit"):
            assert result.cells[0].metadata["source_key"] == "owned_%/target", "source prefix must select before limit"
    else:
        assert result.cells[0].metadata["source_key"] == "owned_%/target", "source prefix must select before limit"
    assert len(await store.query_cells(tenant_id="tenant-a")) == 3


@pytest.mark.asyncio
async def test_search_gate_off_and_read_denial_return_no_cells(tmp_path: Path, config: BrainConfig) -> None:
    """A disabled search stays distinct from no matches and cannot bypass read authority."""
    config.search_cells = config.search_cells.model_copy(update={"enabled": False})
    store = SqliteBrainStore(db_path=str(tmp_path / "search-gate.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="stored gate sentinel")
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_READ) as reader:
            result = await reader.search_cells(
                tenant_id="tenant-a", query_text="stored gate sentinel", scope=SearchScope(mode="tenant")
            )
        async with _client(host, Permissions.ADMIN_READ) as writer:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await writer.search_cells(
                    tenant_id="tenant-a", query_text="stored gate sentinel", scope=SearchScope(mode="tenant")
                )
    assert result.cells == ()
    assert result.summary.decision == "gate_off"
    assert len(await store.query_cells(tenant_id="tenant-a")) == 1


@pytest.mark.asyncio
async def test_search_empty_result_is_applied_in_submitted_tenant_scope(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "search-empty.sqlite3"), vector_dim=8)
    scope = SearchScope(mode="tenant")

    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_READ) as client:
            result = await client.search_cells(
                tenant_id="tenant-a",
                query_text="no matching cells",
                scope=scope,
            )

    assert result.cells == ()
    assert result.summary.decision == "applied"
    assert result.summary.effective_scope == scope


@pytest.mark.asyncio
async def test_search_rejects_tenant_spoof_before_storage(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "search-denied.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="not visible")
    async with _server(_service(store), config) as host:
        async with _client(host, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError):
                await client.search_cells(
                    tenant_id="tenant-b", query_text="not visible", scope=SearchScope(mode="tenant")
                )
    assert len(await store.query_cells(tenant_id="tenant-a")) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [None, 0, 101])
async def test_search_rejects_malformed_payload_before_storage(
    tmp_path: Path, config: BrainConfig, limit: int | None
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "search-malformed.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="bounded sentinel")
    payload: ContextUnitPayload = {"tenant_id": "tenant-a"}
    if limit is not None:
        payload.update(query_text="bounded sentinel", scope={"mode": "tenant"}, limit=limit)
    received: list[contextunit_pb2.ContextUnit] = []
    async with _server(_service(store), config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                async for response in stub.SearchCells(
                    ContextUnit(payload=payload).to_protobuf(contextunit_pb2),
                    metadata=HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(
                        _token(Permissions.BRAIN_READ)
                    ),
                ):
                    received.append(response)
        finally:
            await channel.close()
    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert received == []
    assert len(await store.query_cells(tenant_id="tenant-a")) == 1


@pytest.mark.asyncio
async def test_delete_parser_rejects_before_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "delete-parser.sqlite3"), vector_dim=8)
    async with _server(_service(store), config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.DeleteDocument(
                    ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                    metadata=HmacBackend("platform", _PLATFORM_SECRET).create_grpc_metadata(
                        _token(Permissions.BRAIN_WRITE)
                    ),
                )
        finally:
            await channel.close()
    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert await store.query_cells(tenant_id="tenant-a") == []
