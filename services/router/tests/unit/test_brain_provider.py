"""Canonical BrainProvider boundary tests."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from contextunity.core import ContextUnit
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig, set_core_config
from contextunity.router.modules.providers.storage import brain as brain_provider_module
from contextunity.router.modules.providers.storage.brain import BrainProvider


@dataclass
class TenantScopedBrainBoundary:
    """Typed Brain SDK boundary that exposes only construction and search observations."""

    clients: list[TenantScopedBrainClient] = field(default_factory=list)
    searches: list[tuple[str, str, SearchScope, int, tuple[str, ...]]] = field(default_factory=list)
    upserts: list[tuple[str, str, str, JsonDict | None]] = field(default_factory=list)
    search_result: SearchCellsResult | None = None
    failure: PlatformServiceError | None = None

    def connect(self, *, host: str, token: ContextToken) -> TenantScopedBrainClient:
        client = TenantScopedBrainClient(host=host, token=token, boundary=self)
        self.clients.append(client)
        return client


@dataclass
class TenantScopedBrainClient:
    host: str
    token: ContextToken
    boundary: TenantScopedBrainBoundary

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        limit: int,
        source_types: tuple[str, ...],
    ) -> SearchCellsResult:
        if self.boundary.failure is not None:
            raise self.boundary.failure
        self.boundary.searches.append((tenant_id, query_text, scope, limit, source_types))
        return self.boundary.search_result or SearchCellsResult(
            cells=(),
            summary=SearchCellsSummary(
                decision="applied", effective_scope=SearchScope(mode="tenant")
            ),
        )

    async def upsert_cell(
        self,
        *,
        cell_kind: str,
        tenant_id: str,
        content: str,
        source_type: str,
        metadata: JsonDict | None,
    ) -> JsonDict:
        assert cell_kind == "document"
        self.boundary.upserts.append((tenant_id, content, source_type, metadata))
        return {"id": "cell-1"}


def _provider(
    monkeypatch: pytest.MonkeyPatch, boundary: TenantScopedBrainBoundary
) -> BrainProvider:
    set_core_config(RouterConfig(brain_url="brain:50051"))
    monkeypatch.setattr(brain_provider_module, "BrainClient", boundary.connect)
    return BrainProvider()


@pytest.mark.asyncio
async def test_read_isolates_tenant_scoped_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    boundary = TenantScopedBrainBoundary()
    provider = _provider(monkeypatch, boundary)

    await provider.read("first", filters={"tenant_id": "tenant-a"})
    await provider.read("repeat", filters={"tenant_id": "tenant-a"})
    await provider.read("other", filters={"tenant_id": "tenant-b"})

    assert [client.host for client in boundary.clients] == ["brain:50051", "brain:50051"]
    assert [client.token.allowed_tenants for client in boundary.clients] == [
        ("tenant-a",),
        ("tenant-b",),
    ]


@pytest.mark.asyncio
async def test_read_uses_search_cells_and_projects_canonical_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = TenantScopedBrainBoundary(
        search_result=SearchCellsResult(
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
    )
    provider = _provider(monkeypatch, boundary)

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

    assert boundary.searches == [
        ("tenant-a", "boundary", SearchScope(mode="exact", path="docs"), 3, ("documentation",))
    ]
    assert len(units) == 1
    assert units[0].payload["id"] == "cell-1"
    assert units[0].payload["visibility"] == "tenant"
    assert units[0].payload["content_hash"] == "sha256:abc"


@pytest.mark.asyncio
async def test_upsert_and_sink_use_standalone_upsert_cell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = TenantScopedBrainBoundary()
    provider = _provider(monkeypatch, boundary)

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
    assert boundary.upserts == [
        ("tenant-a", "document body", "auto_extract", {"source": "docs"}),
        ("tenant-a", "second body", "auto_extract", {"source": "ops"}),
    ]


@pytest.mark.asyncio
async def test_typed_sdk_failure_is_not_logged_with_provider_detail(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = TenantScopedBrainBoundary(
        failure=PlatformServiceError("Brain SearchCells failed", code="BRAIN_RPC_FAILED"),
    )
    provider = _provider(monkeypatch, boundary)

    with pytest.raises(PlatformServiceError, match="Brain SearchCells failed"):
        await provider.read("secret-provider-detail", filters={"tenant_id": "tenant-a"})

    assert "secret-provider-detail" not in caplog.text


pytestmark = pytest.mark.ordinary
