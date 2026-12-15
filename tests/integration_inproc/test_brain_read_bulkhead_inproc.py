"""Brain SDK → gRPC → handler bulkhead overload proof via BrainHarness."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager

import pytest
from contextunity.brain.core.config.main import BrainReadBulkheadConfig
from contextunity.brain.service.read_bulkhead import get_brain_read_bulkhead
from contextunity.core import SearchScope
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.search_cells import SearchCellsResult

from tests.integration_inproc.brain.harness import BrainHarness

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


@pytest.fixture
async def bounded_brain_harness(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[BrainHarness, _BlockingEmbedder, asyncio.Event]]:
    embedder = _BlockingEmbedder()
    second_waiting = asyncio.Event()
    holds = 0
    bulkhead_config = BrainReadBulkheadConfig(
        enabled=True,
        global_limit=1,
        per_tenant_limit=1,
        max_queue=1,
        per_tenant_queue_limit=1,
        deadline_ms=2_000,
    )
    async with BrainHarness(
        read_bulkhead=bulkhead_config,
        embedder=embedder,
        vector_backend_available=True,
    ) as harness:
        bulkhead = get_brain_read_bulkhead()
        original_acquire = bulkhead.acquire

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
        try:
            yield harness, embedder, second_waiting
        finally:
            embedder.release.set()


@pytest.mark.asyncio
async def test_search_cells_overload_uses_configured_public_bulkhead(
    bounded_brain_harness: tuple[BrainHarness, _BlockingEmbedder, asyncio.Event],
) -> None:
    harness, embedder, second_waiting = bounded_brain_harness
    tenant_id = "tenant-a"
    async with harness.client(tenant=tenant_id, role="reader") as client:

        async def search() -> SearchCellsResult:
            return await client.search_cells(
                tenant_id=tenant_id,
                query_text="bounded",
                scope=SearchScope(mode="tenant"),
                limit=1,
            )

        first = asyncio.create_task(search())
        await embedder.entered.wait()
        second = asyncio.create_task(search())
        await second_waiting.wait()
        with pytest.raises(PlatformServiceError, match="bulkhead queue capacity exhausted") as captured:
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
