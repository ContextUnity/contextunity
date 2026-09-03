"""Authenticated MatchDuckDB RPC egress contracts."""

from __future__ import annotations

import json
import socket
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

import duckdb
import grpc
import httpx
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.handlers import commerce
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.duckdb_store import DuckDBStore
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder
from contextunity.core.types import ContextUnitPayload

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_SECRET = "match-duckdb-egress-test-secret"
_SIGV4_QUERY = (
    "X-Amz-Algorithm=AWS4-HMAC-SHA256"
    "&X-Amz-Credential=test%2F20260721%2Fus-east-1%2Fs3%2Faws4_request"
    "&X-Amz-Date=20260721T120000Z&X-Amz-Expires=300"
    "&X-Amz-SignedHeaders=host"
    f"&X-Amz-Signature={'a' * 64}"
)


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


@pytest.fixture
def match_duckdb_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="match-duckdb-egress-v1"),
    )
    set_core_config(config)
    try:
        yield config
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


def _object_url(path: str, *, host: str = "bucket.s3.amazonaws.com") -> str:
    return f"https://{host}/{path}?{_SIGV4_QUERY}"


def _metadata(*, permissions: tuple[str, ...] = (Permissions.BRAIN_WRITE,)) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=("tenant-a",),
        agent_id="match-duckdb-egress-inproc",
    )
    return HmacBackend("platform", project_secret=_PLATFORM_SECRET).create_grpc_metadata(token)


def _request(payload: ContextUnitPayload) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _parquet_bytes(path: Path, query: str) -> bytes:
    escaped_path = str(path).replace("'", "''")
    connection = duckdb.connect(":memory:")
    try:
        connection.execute(f"COPY ({query}) TO '{escaped_path}' (FORMAT PARQUET)")
    finally:
        connection.close()
    return path.read_bytes()


def _install_object_transport(
    monkeypatch: pytest.MonkeyPatch,
    *,
    unmatched: bytes,
    canonical: bytes,
) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET" and request.url.path == "/unmatched.parquet":
            return httpx.Response(200, content=unmatched)
        if request.method == "GET" and request.url.path == "/canonical.parquet":
            return httpx.Response(200, content=canonical)
        if request.method == "PUT" and request.url.path == "/leftovers.json":
            return httpx.Response(200)
        return httpx.Response(404)

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        commerce.httpx,
        "AsyncClient",
        partial(async_client, transport=httpx.MockTransport(handle)),
    )
    return requests


def _resolve_object_hosts(
    host: str,
    port: int,
    *_args: object,
    **_kwargs: object,
) -> list[tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple[str, int]]]:
    addresses = ("8.8.8.8", "127.0.0.1") if host == "private-bucket.s3.amazonaws.com" else ("8.8.8.8",)
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port)) for address in addresses]


def _service(store: SqliteBrainStore) -> tuple[BrainService, DuckDBStore]:
    duckdb_store = DuckDBStore()
    return BrainService(storage=store, duckdb=duckdb_store, embedder=_Embedder()), duckdb_store


@pytest.mark.asyncio
async def test_match_duckdb_returns_matches_and_egresses_only_leftovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    match_duckdb_config: BrainConfig,
) -> None:
    unmatched = _parquet_bytes(
        tmp_path / "unmatched.parquet",
        """
        SELECT 'supplier-1' AS supplier_id, 'dealer-a' AS dealer_code,
               'sku-1' AS sku, '' AS ean, 'matched' AS name
        UNION ALL
        SELECT 'supplier-2', 'dealer-b', 'sku-2', '', 'left over'
        """,
    )
    canonical = _parquet_bytes(
        tmp_path / "canonical.parquet",
        "SELECT 7 AS site_id, 'sku-1' AS upc, 'matched' AS title",
    )
    requests = _install_object_transport(monkeypatch, unmatched=unmatched, canonical=canonical)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_object_hosts)
    store = SqliteBrainStore(db_path=str(tmp_path / "match.sqlite3"), vector_dim=8)
    service, duckdb_store = _service(store)

    try:
        async with _server(service, match_duckdb_config) as host:
            channel = grpc.aio.insecure_channel(host)
            stub = brain_pb2_grpc.BrainServiceStub(channel)
            try:
                response = await stub.MatchDuckDB(
                    _request(
                        {
                            "tenant_id": "tenant-a",
                            "unmatched_url": _object_url("unmatched.parquet"),
                            "canonical_url": _object_url("canonical.parquet"),
                            "leftovers_put_url": _object_url("leftovers.json"),
                        }
                    ),
                    metadata=_metadata(permissions=(Permissions.BRAIN_READ,)),
                )
            finally:
                await channel.close()
    finally:
        duckdb_store.close()

    payload = ContextUnit.from_protobuf(response).payload
    assert payload["duckdb_matches"] == [
        {
            "supplier_id": "supplier-1",
            "dealer_code": "dealer-a",
            "site_id": 7,
            "match_type": "exact_sku",
            "confidence": 1.0,
        }
    ]
    assert payload["duckdb_leftovers_count"] == 1
    put_requests = [request for request in requests if request.method == "PUT"]
    assert len(put_requests) == 1
    assert json.loads(put_requests[0].content) == [
        {
            "supplier_id": "supplier-2",
            "dealer_code": "dealer-b",
            "sku": "sku-2",
            "ean": "",
            "name": "left over",
        }
    ]
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_match_duckdb_rejects_missing_read_capability_before_egress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    match_duckdb_config: BrainConfig,
) -> None:
    unmatched = _parquet_bytes(
        tmp_path / "unmatched.parquet",
        "SELECT 'supplier-1' AS supplier_id, 'dealer-a' AS dealer_code, 'sku-1' AS sku, '' AS ean, 'matched' AS name",
    )
    canonical = _parquet_bytes(
        tmp_path / "canonical.parquet",
        "SELECT 7 AS site_id, 'sku-1' AS upc, 'matched' AS title",
    )
    requests = _install_object_transport(monkeypatch, unmatched=unmatched, canonical=canonical)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_object_hosts)
    store = SqliteBrainStore(db_path=str(tmp_path / "denied.sqlite3"), vector_dim=8)
    service, duckdb_store = _service(store)

    try:
        async with _server(service, match_duckdb_config) as host:
            channel = grpc.aio.insecure_channel(host)
            stub = brain_pb2_grpc.BrainServiceStub(channel)
            try:
                with pytest.raises(grpc.aio.AioRpcError) as error:
                    await stub.MatchDuckDB(
                        _request(
                            {
                                "tenant_id": "tenant-a",
                                "unmatched_url": _object_url("unmatched.parquet"),
                                "canonical_url": _object_url("canonical.parquet"),
                                "leftovers_put_url": _object_url("leftovers.json"),
                            }
                        ),
                        metadata=_metadata(permissions=(Permissions.TRACE_WRITE,)),
                    )
            finally:
                await channel.close()
    finally:
        duckdb_store.close()

    assert error.value.code() is grpc.StatusCode.PERMISSION_DENIED
    assert requests == []
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_match_duckdb_rejects_private_egress_without_uploading_leftovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    match_duckdb_config: BrainConfig,
) -> None:
    unmatched = _parquet_bytes(
        tmp_path / "unmatched.parquet",
        "SELECT 'supplier-1' AS supplier_id, 'dealer-a' AS dealer_code, 'sku-1' AS sku, '' AS ean, 'matched' AS name",
    )
    canonical = _parquet_bytes(
        tmp_path / "canonical.parquet",
        "SELECT 7 AS site_id, 'sku-1' AS upc, 'matched' AS title",
    )
    requests = _install_object_transport(monkeypatch, unmatched=unmatched, canonical=canonical)
    monkeypatch.setattr(socket, "getaddrinfo", _resolve_object_hosts)
    store = SqliteBrainStore(db_path=str(tmp_path / "private-egress.sqlite3"), vector_dim=8)
    service, duckdb_store = _service(store)

    try:
        async with _server(service, match_duckdb_config) as host:
            channel = grpc.aio.insecure_channel(host)
            stub = brain_pb2_grpc.BrainServiceStub(channel)
            try:
                with pytest.raises(grpc.aio.AioRpcError) as error:
                    await stub.MatchDuckDB(
                        _request(
                            {
                                "tenant_id": "tenant-a",
                                "unmatched_url": _object_url("unmatched.parquet"),
                                "canonical_url": _object_url("canonical.parquet"),
                                "leftovers_put_url": _object_url(
                                    "leftovers.json", host="private-bucket.s3.amazonaws.com"
                                ),
                            }
                        ),
                        metadata=_metadata(),
                    )
            finally:
                await channel.close()
    finally:
        duckdb_store.close()

    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert [request.method for request in requests] == ["GET", "GET"]
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    (
        {"tenant_id": "tenant-a"},
        {
            "tenant_id": "tenant-a",
            "unmatched_url": _object_url("unmatched.parquet"),
            "canonical_url": _object_url("canonical.parquet"),
            "leftovers_put_url": _object_url("leftovers.json"),
            "query": "INSTALL httpfs",
        },
    ),
    ids=("malformed", "unsupported-query"),
)
async def test_match_duckdb_rejects_malformed_or_unsupported_queries_before_egress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    match_duckdb_config: BrainConfig,
    payload: ContextUnitPayload,
) -> None:
    requests = _install_object_transport(monkeypatch, unmatched=b"", canonical=b"")
    store = SqliteBrainStore(db_path=str(tmp_path / "invalid-request.sqlite3"), vector_dim=8)
    service, duckdb_store = _service(store)

    try:
        async with _server(service, match_duckdb_config) as host:
            channel = grpc.aio.insecure_channel(host)
            stub = brain_pb2_grpc.BrainServiceStub(channel)
            try:
                with pytest.raises(grpc.aio.AioRpcError) as error:
                    await stub.MatchDuckDB(_request(payload), metadata=_metadata())
            finally:
                await channel.close()
    finally:
        duckdb_store.close()

    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert requests == []
    assert await store.query_cells(tenant_id="tenant-a") == []
