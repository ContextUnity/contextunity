"""Bounded C0-on graph-first Engram retrieval through Brain's composite read."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from contextunity.core.context_retrieval import (
    MarkdownContextItem,
    RetrieveContextBudget,
    RetrieveContextRequest,
    RetrieveContextResult,
    ViewContextItem,
)
from contextunity.core.sdk.types import GraphFirstRetrievalExplanationWire
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import JsonDict

from contextunity.router.core.config.models import GraphFirstRetrievalSettings


@runtime_checkable
class _GraphFirstBrainClient(Protocol):
    """Narrow public Brain SDK surface used by graph-first memory reads."""

    async def retrieve_context(self, request: RetrieveContextRequest) -> RetrieveContextResult: ...


@dataclass(frozen=True, slots=True)
class GraphFirstRetrievalResult:
    """Prompt-safe Engram Markdown and its closed retrieval decision."""

    markdown: tuple[str, ...]
    explanation: GraphFirstRetrievalExplanationWire
    raw_facts: JsonDict


async def retrieve_graph_first_memory(
    client: object,
    *,
    tenant_id: str,
    query_text: str,
    scope: SearchScope,
    settings: GraphFirstRetrievalSettings,
    facts_limit: int,
) -> GraphFirstRetrievalResult:
    """Retrieve graph-first context once and project its ordered safe result."""
    if not isinstance(client, _GraphFirstBrainClient):
        raise TypeError("Graph-first retrieval requires Brain's composite retrieval surface")
    del tenant_id  # Identity and tenant scope are carried by verified SDK metadata.
    request = RetrieveContextRequest(
        query_text=query_text,
        scope=scope,
        budget=RetrieveContextBudget(
            max_keyword_cells=settings.max_cells,
            max_semantic_cells=settings.vector_fallback_limit,
            max_engrams=settings.max_engrams,
            max_graph_hops=settings.max_graph_hops,
            max_facts=facts_limit,
            rrf_enabled=settings.rrf_enabled,
            rrf_k=settings.rrf_k,
            max_context_bytes=65_536,
        ),
    )
    result = (await client.retrieve_context(request)).require_applied()
    markdown = tuple(
        item.text if isinstance(item, MarkdownContextItem) else _view_text(item)
        for item in result.items
    )
    raw_facts: JsonDict = {fact.key: fact.value for fact in result.facts}
    return GraphFirstRetrievalResult(
        markdown=markdown,
        explanation=result.explanation,
        raw_facts=raw_facts,
    )


def _view_text(item: ViewContextItem) -> str:
    """Project addressable View line text in its Brain-returned order."""
    return "\n".join(line.text for line in item.lines)


__all__ = ("GraphFirstRetrievalResult", "retrieve_graph_first_memory")
