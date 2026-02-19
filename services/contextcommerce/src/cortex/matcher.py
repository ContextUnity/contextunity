"""Product Matcher - LangGraph agent for semantic product matching.

Uses hybrid search strategy:
1. FAST: Local django-pgvector for product candidates (when available)
2. RICH: gRPC Brain for taxonomy & KG enrichment

Properly handles async gRPC in sync LangGraph nodes via async_to_sync.
"""

from __future__ import annotations

from typing import List, Optional, TypedDict

from asgiref.sync import async_to_sync
from contextcore import ContextUnit, get_context_unit_logger
from langgraph.graph import END, StateGraph

logger = get_context_unit_logger(__name__)


class MatcherState(TypedDict):
    """State for the matcher graph."""

    input_unit: ContextUnit
    query_embedding: Optional[List[float]]
    candidates: List[dict]
    best_match: Optional[dict]
    confidence: float
    enrich_taxonomy: bool
    tenant_id: str


def query_brain_node(state: MatcherState) -> dict:
    """Node: Query ContextBrain for semantic candidates.

    Uses async_to_sync to properly handle async gRPC in sync LangGraph context.
    Implements hybrid strategy: local vector search + Brain enrichment.
    """
    from ..core.clients import BrainClient

    async def _query():
        from core.brain_token import get_brain_service_token

        client = BrainClient(token=get_brain_service_token())
        unit = state["input_unit"]
        query_text = unit.payload.get("name", "") or unit.payload.get("title", "")
        tenant_id = state.get("tenant_id", "default")

        results = []
        try:
            search_results = await client.search(
                tenant_id=tenant_id,
                query_text=query_text,
                limit=10,
                source_types=["product", "dealer_product"],
            )
            for res in search_results:
                results.append(
                    {
                        "id": res.id,
                        "content": res.content,
                        "score": res.score,
                        "metadata": res.metadata,
                    }
                )
        except Exception as e:
            logger.warning(f"Brain search failed, using empty candidates: {e}")

        return results

    candidates = async_to_sync(_query)()
    return {"candidates": candidates}


def local_search_node(state: MatcherState) -> dict:
    """Node: Fast local vector search using django-pgvector.

    This provides quick candidate retrieval without gRPC overhead.
    Falls back gracefully if pgvector is not configured.
    """
    query_embedding = state.get("query_embedding")
    if not query_embedding:
        return {"candidates": []}

    try:
        from catalogue.models import Product

        # Check if Product has embedding field (Phase 4 feature)
        if not hasattr(Product, "semantic_search"):
            return {"candidates": []}

        local_candidates = list(
            Product.semantic_search(
                query_embedding=query_embedding,
                limit=20,
            )
        )

        candidates = [
            {
                "id": str(p.id),
                "content": f"{p.title} - {p.brand.name if p.brand else 'N/A'}",
                "score": 1 - p.distance,  # Convert distance to similarity
                "metadata": {"product_id": p.id, "source": "local"},
            }
            for p in local_candidates
        ]
        return {"candidates": candidates}

    except Exception as e:
        logger.debug(f"Local search not available: {e}")
        return {"candidates": []}


def score_candidates_node(state: MatcherState) -> dict:
    """Node: Score candidates based on SKU, Name, Brand similarity."""
    candidates = state["candidates"]

    if not candidates:
        return {"best_match": None, "confidence": 0.0}

    input_unit = state["input_unit"]
    input_sku = input_unit.payload.get("sku", "")
    input_unit.payload.get("name", "").lower()
    input_brand = input_unit.payload.get("brand", "").lower()

    scored = []
    for c in candidates:
        score = c.get("score", 0.0)

        # Boost for SKU match
        c_sku = c.get("metadata", {}).get("sku", "")
        if c_sku and c_sku == input_sku:
            score += 0.3

        # Boost for brand match
        c_brand = c.get("metadata", {}).get("brand", "").lower()
        if c_brand and c_brand == input_brand:
            score += 0.1

        scored.append((score, c))

    # Sort by score descending
    scored.sort(key=lambda x: x[0], reverse=True)

    best_score, best_match = scored[0]
    confidence = min(best_score, 1.0)

    return {"best_match": best_match, "confidence": confidence}


def enrich_taxonomy_node(state: MatcherState) -> dict:
    """Node: Enrich best match with taxonomy from Brain."""
    if not state.get("enrich_taxonomy", False):
        return {}

    best_match = state.get("best_match")
    if not best_match:
        return {}

    from ..core.clients import BrainClient

    async def _enrich():
        from core.brain_token import get_brain_service_token

        BrainClient(token=get_brain_service_token())
        try:
            # Get taxonomy for the matched product
            # This would use Brain's taxonomy lookup API
            # For now, just return the match as-is
            return best_match
        except Exception as e:
            logger.warning(f"Taxonomy enrichment failed: {e}")
            return best_match

    enriched = async_to_sync(_enrich)()
    return {"best_match": enriched}


def should_use_local(state: MatcherState) -> str:
    """Router: Decide whether to use local or brain search."""
    if state.get("query_embedding"):
        return "local_search"
    return "query_brain"


# Build the Graph
workflow = StateGraph(MatcherState)

# Add nodes
workflow.add_node("query_brain", query_brain_node)
workflow.add_node("local_search", local_search_node)
workflow.add_node("score_candidates", score_candidates_node)
workflow.add_node("enrich_taxonomy", enrich_taxonomy_node)

# Conditional entry point based on whether we have embeddings
workflow.set_entry_point("query_brain")

# For future: conditional routing to local_search when embedding available
# workflow.add_conditional_edges("start", should_use_local, ...)

workflow.add_edge("query_brain", "score_candidates")
workflow.add_edge("local_search", "score_candidates")
workflow.add_edge("score_candidates", "enrich_taxonomy")
workflow.add_edge("enrich_taxonomy", END)

matcher_agent = workflow.compile()


async def match_product(
    name: str,
    sku: str = "",
    brand: str = "",
    tenant_id: str = "default",
    enrich_taxonomy: bool = False,
) -> dict:
    """Convenience function to run matcher agent.

    Args:
        name: Product name to match.
        sku: Product SKU (optional, boosts matching).
        brand: Brand name (optional, boosts matching).
        tenant_id: Tenant for multi-tenant isolation.
        enrich_taxonomy: Whether to enrich result with taxonomy.

    Returns:
        Dict with best_match and confidence.
    """
    unit = ContextUnit(
        payload={
            "name": name,
            "sku": sku,
            "brand": brand,
        },
        provenance=["commerce:matcher"],
    )

    state = MatcherState(
        input_unit=unit,
        query_embedding=None,
        candidates=[],
        best_match=None,
        confidence=0.0,
        enrich_taxonomy=enrich_taxonomy,
        tenant_id=tenant_id,
    )

    result = matcher_agent.invoke(state)
    return {
        "best_match": result.get("best_match"),
        "confidence": result.get("confidence", 0.0),
    }


__all__ = ["matcher_agent", "match_product", "MatcherState"]
