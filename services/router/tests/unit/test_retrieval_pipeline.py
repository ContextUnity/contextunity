from __future__ import annotations

import pytest
from contextunity.core import ContextToken, ContextUnit
from contextunity.core.types import JsonDict

from contextunity.router.core import BaseProvider
from contextunity.router.core.registry import register_provider
from contextunity.router.cortex.types import GraphState, is_graph_state
from contextunity.router.modules.retrieval.rag import RagPipeline


@register_provider("test-rag-lineage")
class LineageProvider(BaseProvider):
    """Public provider fixture registered through the Router component registry."""

    async def read(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: JsonDict | None = None,
    ) -> list[ContextUnit]:
        _ = query, limit, filters
        return [
            ContextUnit(
                payload={
                    "source_type": "book",
                    "content": "Provider evidence establishes the answer.",
                    "title": "Provider Evidence",
                    "book_title": "Provider Evidence",
                    "page_start": 17,
                    "metadata": {
                        "provider": "test-rag-lineage",
                        "evidence_ref": "provider:document:17",
                    },
                },
                provenance=["provider:test-rag-lineage:document:17"],
            )
        ]

    async def sink(self, unit: ContextUnit) -> None:
        _ = unit


def _retrieval_state(*, user_query: object) -> GraphState:
    state: object = {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant-a",
        "session_id": "session-a",
        "platform": "grpc",
        "access_token": ContextToken(token_id="test-token", permissions=("RAG_READ",)),
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": {},
        "intermediate_results": {},
        "_last_node": "retrieve",
        "_raw_output": "",
        "dynamic": {
            "enable_rag": True,
            "user_query": user_query,
        },
    }
    assert is_graph_state(state)
    return state


@pytest.mark.asyncio
async def test_retrieval_pipeline_returns_empty_on_empty_query() -> None:
    result = await RagPipeline().execute(_retrieval_state(user_query=""))

    assert result.retrieved_docs == []
    assert result.citations == []


@pytest.mark.asyncio
async def test_retrieval_pipeline_closes_on_malformed_query() -> None:
    result = await RagPipeline().execute(_retrieval_state(user_query=object()))

    assert result.retrieved_docs == []
    assert result.citations == []


@pytest.mark.asyncio
async def test_rag_pipeline_execute_preserves_provider_document_citation_evidence_lineage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_PROVIDER", "test-rag-lineage")

    result = await RagPipeline().execute(_retrieval_state(user_query="provider evidence"))

    assert len(result.retrieved_docs) == 1
    assert len(result.citations) == 1
    document = result.retrieved_docs[0]
    citation = result.citations[0]
    assert document.metadata == {
        "provider": "test-rag-lineage",
        "evidence_ref": "provider:document:17",
    }
    assert citation.metadata == document.metadata
    assert citation.content == document.content
    assert citation.page_start == document.page_start == 17


pytestmark = pytest.mark.ordinary
