"""Brain SDK → gRPC → handler bulkhead overload proof."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import grpc
import pytest
<<<<<<< HEAD
from contextunity.brain.core.config import BrainConfig, set_core_config
from contextunity.brain.core.config.main import BrainReadBulkheadConfig
=======
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.service import read_bulkhead
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.service.read_bulkhead import get_brain_read_bulkhead, reset_brain_read_bulkhead
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, SearchScope, TokenBuilder, brain_pb2_grpc
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.core.search_cells import SearchCellsResult

pytestmark = pytest.mark.inproc


class _BlockingEmbedder:
    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def embed_query_async(self, text: str) -> list[float]:
        _ = text
        self.entered.set()
        await self.release.wait()
        return [0.0] * 8

    async def embed_document_async(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8

    def embed(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8


class _BoundedBrain:
    def __init__(self, address: str, embedder: _BlockingEmbedder, second_waiting: asyncio.Event) -> None:
        self.address = address
        self.embedder = embedder
        self.second_waiting = second_waiting


@pytest.fixture
async def bounded_brain_addr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    brain_permission_config: BrainConfig,
) -> AsyncIterator[_BoundedBrain]:
    embedder = _BlockingEmbedder()
    storage = SqliteBrainStore(db_path=str(tmp_path / "bulkhead.sqlite3"), vector_dim=8)
    monkeypatch.setattr(storage, "vector_backend_available", lambda: True)
    configured = brain_permission_config.model_copy(
        update={
            "read_bulkhead": BrainReadBulkheadConfig(
                enabled=True,
                global_limit=1,
                per_tenant_limit=1,
                max_queue=1,
                per_tenant_queue_limit=1,
                deadline_ms=2_000,
            )
        }
    )
    set_core_config(configured)
    reset_brain_read_bulkhead()
    bulkhead = get_brain_read_bulkhead()
    original_acquire = bulkhead.acquire
    second_waiting = asyncio.Event()
    holds = 0

    @asynccontextmanager
    async def acquire_and_signal(tenant_id: str) -> AsyncGenerator[None, None]:
        nonlocal holds
        holds += 1
        if holds >= 2:
            second_waiting.set()
        try:
            async with original_acquire(tenant_id):
                yield
        finally:
            holds -= 1

    monkeypatch.setattr(bulkhead, "acquire", acquire_and_signal)
    service = BrainService(storage=storage, embedder=embedder)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=brain_permission_config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield _BoundedBrain(f"127.0.0.1:{port}", embedder, second_waiting)
    finally:
        embedder.release.set()
        await server.stop(5.0)
        reset_brain_read_bulkhead()


def _token(token_builder: TokenBuilder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read",),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
        user_id="user-a",
    )


@pytest.mark.asyncio
async def test_search_cells_overload_uses_configured_public_bulkhead(
    bounded_brain_addr: _BoundedBrain,
    token_builder: TokenBuilder,
) -> None:
    tenant_id = "tenant-a"
    client = BrainClient(host=bounded_brain_addr.address, token=_token(token_builder, tenant_id))

    async def search() -> SearchCellsResult:
        return await client.search_cells(
            tenant_id=tenant_id,
            query_text="bounded",
            scope=SearchScope(mode="tenant"),
            limit=1,
        )

    try:
        first = asyncio.create_task(search())
        await bounded_brain_addr.embedder.entered.wait()
        second = asyncio.create_task(search())
        await bounded_brain_addr.second_waiting.wait()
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
        bounded_brain_addr.embedder.release.set()
        await asyncio.gather(first, second)
    finally:
        await client.channel.close()
