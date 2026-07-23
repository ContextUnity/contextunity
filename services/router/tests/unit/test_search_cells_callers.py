"""Consolidated canonical SearchCells caller proof for CU-461."""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from contextunity.core import BrainClient
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsGateOffError,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)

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


def _memory_manager(client: BrainClient) -> MemoryManager:
    manager = object.__new__(MemoryManager)
    manager._tenant_id = "tenant-a"
    manager.brain = client
    return manager


def _prompt_generator(client: BrainClient) -> SubAgentPromptGenerator:
    generator = SubAgentPromptGenerator(brain_endpoint="brain:50051")
    generator._brain_clients = {"tenant-a": client}
    return generator


@pytest.mark.asyncio
async def test_memory_manager_uses_tenant_scope_and_consumes_summary() -> None:
    client = AsyncMock(spec=BrainClient)
    client.search_cells.return_value = _applied()
    client.query_conversation_history.return_value = []

    context = await _memory_manager(client).compile_context("user-a", "bounded query")

    client.search_cells.assert_awaited_once_with(
        tenant_id="tenant-a",
        query_text="bounded query",
        scope=SearchScope(mode="tenant"),
        limit=5,
    )
    assert context == "### Relevant Knowledge\ncanonical result"


@pytest.mark.asyncio
async def test_memory_manager_propagates_gate_off() -> None:
    client = AsyncMock(spec=BrainClient)
    client.search_cells.return_value = _gate_off()

    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        await _memory_manager(client).compile_context("user-a", "bounded query")


@pytest.mark.asyncio
async def test_prompt_memory_callers_use_explicit_scope_and_source_filters() -> None:
    client = AsyncMock(spec=BrainClient)
    client.search_cells.side_effect = [_applied(), _applied(source_type="procedural")]
    generator = _prompt_generator(client)

    semantic = await generator._query_semantic_memory("query", "tenant-a", limit=3)
    procedural = await generator._query_procedural_memory("worker", "task", "tenant-a", limit=4)

    assert semantic[0]["content"] == "canonical result"
    assert procedural[0]["content"] == "canonical result"
    assert client.search_cells.await_args_list[0].kwargs == {
        "tenant_id": "tenant-a",
        "query_text": "query",
        "scope": SearchScope(mode="tenant"),
        "limit": 3,
        "source_types": ("semantic",),
    }
    assert client.search_cells.await_args_list[1].kwargs == {
        "tenant_id": "tenant-a",
        "query_text": "worker task tools examples",
        "scope": SearchScope(mode="tenant"),
        "limit": 4,
        "source_types": ("procedural",),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("memory_kind", ["semantic", "procedural"])
async def test_prompt_memory_callers_propagate_gate_off(memory_kind: str) -> None:
    client = AsyncMock(spec=BrainClient)
    client.search_cells.return_value = _gate_off()
    generator = _prompt_generator(client)

    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        if memory_kind == "semantic":
            await generator._query_semantic_memory("query", "tenant-a")
        else:
            await generator._query_procedural_memory("worker", "task", "tenant-a")


def test_direct_router_search_cells_call_inventory_is_canonical() -> None:
    router_root = Path(__file__).parents[2] / "src" / "contextunity" / "router"
    observed: Counter[str] = Counter()

    for source_path in router_root.rglob("*.py"):
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "search_cells"
            ):
                continue
            relative = source_path.relative_to(router_root).as_posix()
            observed[relative] += 1
            keyword_names = {keyword.arg for keyword in node.keywords}
            assert {"tenant_id", "query_text", "scope", "limit"} <= keyword_names
            assert "scope_path" not in keyword_names
            assert None not in keyword_names

    assert observed == Counter(
        {
            "core/memory.py": 1,
            "cortex/subagents/prompt_generator.py": 2,
            "cortex/udb_reporter.py": 2,
            "modules/providers/storage/brain.py": 1,
        }
    )
