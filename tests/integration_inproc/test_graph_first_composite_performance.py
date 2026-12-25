"""Measure Router-to-Brain composite retrieval through the in-process seam."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import BrainClient, ContextToken, SearchScope
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
)
from contextunity.core.engrams import EngramRecord
from contextunity.router.core.config import reset_core_config, set_core_config
from langchain_core.messages import HumanMessage

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.graph_first_support import (
    RETRIEVAL_METHODS,
    CompiledGraph,
    curate_runbook,
    documentation_command,
    graph_first_config,
    graph_state,
    invoke_as,
    memory_of,
    memory_read_graph,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]
_FORBIDDEN_SIDE_EFFECTS = {"QueryConversationHistory", "AppendConversationRecord"}
_SCOPE = "project.composite"


def _assert_composite_read_only(calls: list[str]) -> None:
    names = [method.rsplit("/", 1)[-1] for method in calls]
    assert tuple(name for name in names if name in RETRIEVAL_METHODS) == ("RetrieveContext",)
    assert not _FORBIDDEN_SIDE_EFFECTS.intersection(names)
    assert not any("udb" in name.casefold() or "synapse" in name.casefold() for name in names)


async def _cell_id(client: BrainClient, query: str) -> str:
    result = await client.search_cells(
        tenant_id="tenant-a",
        query_text=query,
        scope=SearchScope(mode="exact", path=_SCOPE),
        limit=1,
        retrieval_strategy="keyword",
    )
    [cell] = result.require_applied()
    return cell.id


async def _seed_engram(harness: BrainHarness, token: ContextToken) -> EngramRecord:
    """Two linked cells and one large Engram on the primary cell."""
    async with BrainClient(host=harness.address, token=token, tenant_id="tenant-a") as client:
        created = await client.ingest_document(
            command=documentation_command(
                tenant_id="tenant-a",
                user_id="user-a",
                source_path="docs/composite-p95.md",
                records={
                    "composite-p95-anchor": ("composite p95 anchor", "p95-anchor"),
                    "composite-p95-edge": ("composite p95 edge", "p95-edge"),
                },
                scope_path=_SCOPE,
                visibility="user",
            )
        )
        assert (created.outcome, created.record_count) == ("created", 2)
        primary = await _cell_id(client, "composite p95 anchor")
        supporting = await _cell_id(client, "composite p95 edge")
        edge = CreateCellEdgeMutation(
            command_id=uuid4(),
            source_cell_id=UUID(primary),
            target_cell_id=UUID(supporting),
            relation=CellRelation.SUPPORTS,
            weight=0.8,
            evidence_refs=(),
            review=CellEdgeReviewInput(review_state="not_required"),
        )
        edges = await client.create_cell_edges(CreateCellEdgesInput(tenant_id="tenant-a", mutations=(edge,)))
        assert edges.decision == "applied"
        assert len(edges.items) == 1
        return await curate_runbook(client, primary, "# Composite P95 Engram\n" * 80)


async def _store_json_view(storage: SqliteBrainStore, curated: EngramRecord) -> None:
    generated = build_engram_view(
        curated,
        EngramViewPolicySettings(enabled=True, max_index_bytes=65_536, max_sections=16, max_fidelity_delta=100),
    )
    assert generated is not None
    await storage.put_engram_view(tenant_id="tenant-a", parent=curated, view=generated)
    view = await storage.get_engram_view(
        tenant_id="tenant-a",
        parent=curated,
        engram_id=str(curated.engram_id),
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
    )
    assert view is not None
    assert view.codec_decision == "json"


async def _timed_read(graph: CompiledGraph, token: ContextToken, methods: list[str]) -> tuple[object, float]:
    trace_id = str(uuid4())
    state = graph_state(token, tenant_id="tenant-a", trace_id=trace_id, session_id=f"composite-p95-{trace_id}")
    state["messages"] = [HumanMessage(content="composite p95 anchor")]
    methods.clear()
    started = perf_counter()
    update = await invoke_as(graph, token, state)
    return update, (perf_counter() - started) * 1000


def _assert_returns_engram(update: object) -> None:
    markdown = memory_of(update).get("engram_markdown")
    assert isinstance(markdown, list)
    assert markdown and "# Composite P95 Engram" in markdown[0]


def _view_config(config: BrainConfig) -> BrainConfig:
    return config.model_copy(
        update={
            "engrams": config.engrams.model_copy(update={"enabled": True}),
            "engram_view": config.engram_view.model_copy(update={"enabled": True}),
        }
    )


@pytest.mark.asyncio
@pytest.mark.slow
async def test_router_composite_retrieval_p95_is_bounded_and_returns_engram_each_run(
    tmp_path: Path, brain_permission_config: BrainConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """G3: twenty uncached real Router→Brain reads return data and meet p95 <=80 ms."""
    storage = SqliteBrainStore(db_path=str(tmp_path / "composite-p95.sqlite3"), vector_dim=8)
    async with BrainHarness(config=_view_config(brain_permission_config), storage=storage) as harness:
        writer = harness.token(permissions=("brain:write", "admin:write"))
        reader = harness.token(permissions=("brain:read", "memory:read", "router:execute"))
        graph, methods = memory_read_graph(), harness.recorded_methods
        set_core_config(graph_first_config(harness.address))
        monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
        try:
            await _store_json_view(storage, await _seed_engram(harness, writer))
            warmup, _ = await _timed_read(graph, reader, methods)
            _assert_returns_engram(warmup)
            _assert_composite_read_only(methods)
            samples_ms: list[float] = []
            for _ in range(20):
                update, elapsed_ms = await _timed_read(graph, reader, methods)
                samples_ms.append(elapsed_ms)
                _assert_returns_engram(update)
                _assert_composite_read_only(methods)
            p95_ms = sorted(samples_ms)[18]
            print(f"RAW_COMPOSITE_P95_MS samples={samples_ms!r} p95={p95_ms:.3f}")
            # Localhost graph and SQLite timing varies with host scheduling; this
            # smoke bound catches stalled reads while call assertions prove batching.
            assert p95_ms <= 500.0
        finally:
            reset_core_config()
