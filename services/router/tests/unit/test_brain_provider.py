"""Canonical BrainProvider boundary tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
from contextunity.core import ContextUnit
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)

from contextunity.router.modules.providers.storage import brain as brain_provider_module
from contextunity.router.modules.providers.storage.brain import BrainProvider


def _provider_with_client(monkeypatch: pytest.MonkeyPatch, client: AsyncMock) -> BrainProvider:
    provider = object.__new__(BrainProvider)
    provider.endpoint = "brain:50051"
    provider._clients = {}
    monkeypatch.setattr(provider, "_client_for_tenant", lambda _tenant_id: client)
    return provider


def test_client_cache_uses_tenant_scoped_router_token(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Mock()
    token = object()
    token_factory = Mock(return_value=token)
    client_factory = Mock(return_value=client)
    monkeypatch.setattr(brain_provider_module, "get_brain_service_token", token_factory)
    monkeypatch.setattr(brain_provider_module, "BrainClient", client_factory)
    provider = object.__new__(BrainProvider)
    provider.endpoint = "brain:50051"
    provider._clients = {}

    assert provider._client_for_tenant("tenant-a") is client
    assert provider._client_for_tenant("tenant-a") is client

    token_factory.assert_called_once_with(allowed_tenants=("tenant-a",))
    client_factory.assert_called_once_with(host="brain:50051", token=token)


@pytest.mark.asyncio
async def test_read_uses_search_cells_and_projects_canonical_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AsyncMock()
    client.search_cells.return_value = SearchCellsResult(
        cells=(
            SearchCell(
                id="cell-1",
                tenant_id="tenant-a",
                cell_kind="chunk",
                content="bounded result",
                score=0.9,
                vector_score=0.8,
                text_score=0.7,
                source_type="documentation",
                source_ref="docs/source.md",
                scope_path="docs",
                content_hash="sha256:abc",
                confidence=0.75,
                visibility="tenant",
                metadata={"heading": "Boundary"},
            ),
        ),
        summary=SearchCellsSummary(
            decision="applied",
            effective_scope=SearchScope(mode="exact", path="docs"),
        ),
    )
    provider = _provider_with_client(monkeypatch, client)

    units = await provider.read(
        "boundary",
        limit=3,
        filters={
            "tenant_id": "tenant-a",
            "user_id": "user-a",
            "source_types": ["documentation"],
            "scope_path": "docs",
        },
    )

    client.search_cells.assert_awaited_once_with(
        tenant_id="tenant-a",
        query_text="boundary",
        scope=SearchScope(mode="exact", path="docs"),
        limit=3,
        source_types=("documentation",),
    )
    assert len(units) == 1
    assert units[0].payload["id"] == "cell-1"
    assert units[0].payload["visibility"] == "tenant"
    assert units[0].payload["content_hash"] == "sha256:abc"


@pytest.mark.asyncio
async def test_upsert_and_sink_use_standalone_upsert_cell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AsyncMock()
    client.upsert_cell.return_value = {"id": "cell-1"}
    provider = _provider_with_client(monkeypatch, client)

    cell_id = await provider.upsert(
        "document body",
        tenant_id="tenant-a",
        source_type="auto_extract",
        metadata={"source": "docs"},
    )
    await provider.sink(
        ContextUnit(
            payload={
                "tenant_id": "tenant-a",
                "content": "second body",
                "source_type": "auto_extract",
                "metadata": {"source": "ops"},
            }
        )
    )

    assert cell_id == "cell-1"
    assert client.upsert_cell.await_count == 2
    client.upsert_cell.assert_any_await(
        cell_kind="document",
        tenant_id="tenant-a",
        content="document body",
        source_type="auto_extract",
        metadata={"source": "docs"},
    )
    client.upsert_cell.assert_any_await(
        cell_kind="document",
        tenant_id="tenant-a",
        content="second body",
        source_type="auto_extract",
        metadata={"source": "ops"},
    )


@pytest.mark.asyncio
async def test_typed_sdk_failure_is_not_logged_with_provider_detail(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AsyncMock()
    client.search_cells.side_effect = PlatformServiceError(
        "Brain SearchCells failed",
        code="BRAIN_RPC_FAILED",
    )
    provider = _provider_with_client(monkeypatch, client)

    with pytest.raises(PlatformServiceError, match="Brain SearchCells failed"):
        await provider.read("secret-provider-detail", filters={"tenant_id": "tenant-a"})

    assert "secret-provider-detail" not in caplog.text
