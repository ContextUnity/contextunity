"""Brain SDK -> gRPC -> handler bulkhead overload proof."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import grpc
import pytest
from contextunity.core import ContextToken, SearchScope
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient

pytestmark = pytest.mark.inproc


class _BlockingEmbedder:
    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def embed_query_async(self, _text: str) -> list[float]:
        self.entered.set()
        await self.release.wait()
        return [0.0] * 8

    async def embed_document_async(self, _text: str) -> list[float]:
        return [0.0] * 8

    async def embed_async(self, _text: str) -> list[float]:
        return [0.0] * 8

    def embed(self, _text: str) -> list[float]:
        return [0.0] * 8


@pytest.fixture
async def bounded_brain_addr(tmp_path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[str, _BlockingEmbedder]]:
    from contextunity.brain.service import read_bulkhead
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.service.read_bulkhead import BrainReadBulkhead
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    embedder = _BlockingEmbedder()
    storage = SqliteBrainStore(db_path=str(tmp_path / "bulkhead.sqlite3"), vector_dim=8)
    monkeypatch.setattr(storage, "vector_backend_available", lambda: True)
    monkeypatch.setattr(
        read_bulkhead,
        "_read_bulkhead",
        BrainReadBulkhead(
            enabled=True,
            global_limit=1,
            per_tenant_limit=1,
            max_queue=1,
            per_tenant_queue_limit=1,
            deadline_ms=2_000,
        ),
    )
    service = BrainService(storage=storage, embedder=embedder)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}", embedder
    finally:
        embedder.release.set()
        await server.stop(5.0)


def _token(token_builder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read",),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
        user_id="user-a",
    )


@pytest.mark.asyncio
async def test_search_cells_overload_rejects_third_request(
    bounded_brain_addr: tuple[str, _BlockingEmbedder],
    token_builder,
) -> None:
    address, embedder = bounded_brain_addr
    tenant_id = "tenant-a"
    client = BrainClient(host=address, token=_token(token_builder, tenant_id))

    async def search() -> object:
        return await client.search_cells(
            tenant_id=tenant_id,
            query_text="bounded",
            scope=SearchScope(mode="tenant"),
            limit=1,
        )

    first = asyncio.create_task(search())
    await embedder.entered.wait()
    second = asyncio.create_task(search())
    await asyncio.sleep(0.02)
    with pytest.raises(
        PlatformServiceError,
        match="bulkhead queue capacity exhausted",
    ) as captured:
        await search()
    public_error = str(captured.value)
    assert "RESOURCE_EXHAUSTED" in public_error
    for diagnostic_key in (
        "waiting_global",
        "waiting_global_limit",
        "waiting_tenant",
        "waiting_tenant_limit",
    ):
        assert diagnostic_key not in public_error
    embedder.release.set()
    await asyncio.gather(first, second)
    await client.channel.close()
