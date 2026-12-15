"""C6 embedding materialization and semantic Engram fallback ranking contracts."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core import SearchScope
from contextunity.core.sdk.payload import get_bool, get_str
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.memory_injection.prompt import (
    format_memory_context_for_prompt,
)

from tests.integration_inproc.brain.harness import RecordingBoundaryInterceptor
from tests.integration_inproc.retrieval._support import (
    TENANT_ID,
    compile_memory_graph,
    engram_command,
    graph_first_harness,
    invoke_memory_graph,
    materialize_keyword_and_semantic_cells,
    retrieval_family_methods,
    router_graph_first_env,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_QUERY_TEXT = "w0b keyword anchor"
_KEYWORD_TEXT = f"{_QUERY_TEXT} textual-marker"
_SEMANTIC_TEXT = "semantic-candidate-25632"
_SEMANTIC_MARKDOWN = "# W0B semantic Engram"


@pytest.mark.asyncio
async def test_embedding_materialization_separates_keyword_and_semantic_candidates() -> None:
    """Materialized vectors separate keyword and semantic search candidates deterministically."""
    async with graph_first_harness(materialized=True) as harness:
        pair = await materialize_keyword_and_semantic_cells(
            harness, keyword_text=_KEYWORD_TEXT, semantic_text=_SEMANTIC_TEXT
        )
        scope = SearchScope(mode="tenant")
        async with harness.client(tenant=TENANT_ID, role="reader") as reader:
            kw_cells = (
                await reader.search_cells(
                    tenant_id=TENANT_ID, query_text=_QUERY_TEXT, scope=scope, limit=1, retrieval_strategy="keyword"
                )
            ).require_applied()
            sem_cells = (
                await reader.search_cells(
                    tenant_id=TENANT_ID, query_text=_QUERY_TEXT, scope=scope, limit=1, retrieval_strategy="semantic"
                )
            ).require_applied()
    assert pair.ingest_outcomes == ("created", "created")
    assert pair.keyword_cell_id != pair.semantic_cell_id
    assert pair.keyword_content_hash is not None and pair.semantic_content_hash is not None
    assert pair.capability["status"] == "ready" and pair.capability["vector_backend_available"] is True
    assert [get_str(r, "status") for r in pair.enqueue_receipts] == ["pending", "pending"]
    assert pair.claimed_count == 2
    assert [get_str(r, "status") for r in pair.embed_receipts] == ["ready", "ready"]
    assert all(
        get_str(s, "status") == "ready" and get_bool(s, "vector_present") is True for s in pair.embedding_statuses
    )
    assert [cell.id for cell in kw_cells] == [pair.keyword_cell_id] and kw_cells[0].vector_score is None
    assert [cell.id for cell in sem_cells] == [pair.semantic_cell_id] and sem_cells[0].vector_score is not None


@pytest.mark.asyncio
async def test_compiled_router_falls_back_once_to_distinct_materialized_semantic_engram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Compiled Router falls back once to the distinct materialized semantic Engram."""
    recorder = RecordingBoundaryInterceptor()
    async with graph_first_harness(recorder=recorder, materialized=True) as harness:
        pair = await materialize_keyword_and_semantic_cells(
            harness, keyword_text=_KEYWORD_TEXT, semantic_text=_SEMANTIC_TEXT
        )
        async with harness.client(tenant=TENANT_ID, role="curator") as curator:
            curated = await curator.curate_engram(
                engram_command(cell_id=UUID(pair.semantic_cell_id), markdown=_SEMANTIC_MARKDOWN)
            )
            assert curated.eligibility.eligible is True
        router_token = harness.token(tenant=TENANT_ID, role="router_reader")
        with router_graph_first_env(harness.address, monkeypatch):
            compiled = compile_memory_graph()
            recorder.methods.clear()
            observable = await invoke_memory_graph(compiled, router_token, _QUERY_TEXT)
    memory = observable.get("memory")
    assert is_object_dict(memory)
    assert memory.get("engram_markdown") == [_SEMANTIC_MARKDOWN]
    prompt = format_memory_context_for_prompt(observable)
    assert prompt is not None
    assert _SEMANTIC_MARKDOWN in prompt
    assert retrieval_family_methods(recorder.methods) == ("/contextunity.brain.BrainService/RetrieveContext",)
