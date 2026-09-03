"""Consolidated canonical SearchCells caller proof."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsGateOffError,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken

from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config.models import RouterSection
from contextunity.router.core.memory import MemoryManager
from contextunity.router.cortex.subagents.prompt_generator import SubAgentPromptGenerator


def _applied(*, source_type: str = "semantic") -> SearchCellsResult:
    return SearchCellsResult(
        cells=(
            SearchCell(
                id="cell-1",
                tenant_id="tenant-a",
                cell_kind="chunk",
                content="canonical result",
                score=0.9,
                source_type=source_type,
            ),
        ),
        summary=SearchCellsSummary(
            decision="applied",
            effective_scope=SearchScope(mode="tenant"),
        ),
    )


def _gate_off() -> SearchCellsResult:
    return SearchCellsResult(
        cells=(),
        summary=SearchCellsSummary(decision="gate_off"),
    )


@dataclass(frozen=True)
class SearchCall:
    tenant_id: str
    query_text: str
    source_types: tuple[str, ...]


@dataclass
class BrainSearchBoundary:
    gate_off: bool = False
    searches: list[SearchCall] = field(default_factory=list)

    def connect(
        self,
        *,
        token: ContextToken,
        host: str | None = None,
        tenant_id: str | None = None,
    ) -> BrainSearchClient:
        _ = host
        _ = tenant_id
        return BrainSearchClient(self, token)


@dataclass
class BrainSearchClient:
    boundary: BrainSearchBoundary
    token: ContextToken

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        limit: int,
        source_types: tuple[str, ...] = (),
    ) -> SearchCellsResult:
        assert scope == SearchScope(mode="tenant")
        self.boundary.searches.append(SearchCall(tenant_id, query_text, source_types))
        if self.boundary.gate_off:
            return _gate_off()
        source_type = source_types[0] if source_types else "semantic"
        return _applied(source_type=source_type)

    async def query_conversation_history(self, **kwargs: object) -> list[object]:
        _ = kwargs
        return []


def _install_brain_boundary(
    monkeypatch: pytest.MonkeyPatch,
    boundary: BrainSearchBoundary,
) -> None:
    import contextunity.router.core.memory as memory_module
    import contextunity.router.cortex.subagents.prompt_generator as prompt_module

    monkeypatch.setattr(memory_module, "BrainClient", boundary.connect)
    monkeypatch.setattr(prompt_module, "BrainClient", boundary.connect)


def _memory_manager() -> MemoryManager:
    return MemoryManager(
        RouterConfig(router=RouterSection(tenants=["tenant-a"])), tenant_id="tenant-a"
    )


@pytest.mark.asyncio
async def test_memory_manager_compile_context_returns_tenant_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = BrainSearchBoundary()
    _install_brain_boundary(monkeypatch, boundary)

    context = await _memory_manager().compile_context("user-a", "bounded query")

    assert context == "### Relevant Knowledge\ncanonical result"
    assert boundary.searches == [SearchCall("tenant-a", "bounded query", ())]


@pytest.mark.asyncio
async def test_memory_manager_compile_context_propagates_gate_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = BrainSearchBoundary(gate_off=True)
    _install_brain_boundary(monkeypatch, boundary)

    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        await _memory_manager().compile_context("user-a", "bounded query")


@pytest.mark.asyncio
async def test_prompt_manifest_reads_tenant_scoped_semantic_and_procedural_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = BrainSearchBoundary()
    _install_brain_boundary(monkeypatch, boundary)
    generator = SubAgentPromptGenerator(brain_endpoint="brain:50051")

    manifest = await generator.generate_manifest(
        {"description": "task", "context": "query"}, "worker", "tenant-a", limit=4
    )

    assert "canonical result" in manifest
    assert boundary.searches == [
        SearchCall("tenant-a", "task query", ("semantic",)),
        SearchCall("tenant-a", "worker task tools examples", ("procedural",)),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("memory_kind", ["semantic", "procedural"])
async def test_prompt_manifest_propagates_gate_off(
    memory_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = memory_kind
    boundary = BrainSearchBoundary(gate_off=True)
    _install_brain_boundary(monkeypatch, boundary)
    generator = SubAgentPromptGenerator(brain_endpoint="brain:50051")

    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        await generator.generate_manifest({"description": "task"}, memory_kind, "tenant-a")


pytestmark = pytest.mark.ordinary
