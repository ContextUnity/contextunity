from typing import TypedDict, List, Optional
from langgraph.graph import StateGraph, END
from contextcore import ContextUnit
from ..core.clients import BrainClient


class MatcherState(TypedDict):
    input_unit: ContextUnit
    candidates: List[dict]
    best_match: Optional[dict]
    confidence: float


def query_brain_node(state: MatcherState):
    """Node: Query ContextBrain for semantic candidates."""
    client = BrainClient()
    unit = state["input_unit"]

    # Enrich unit with search intent
    unit.payload["search_query"] = unit.payload.get("name", "")

    candidates = []
    for resp in client.query_memory(unit):
        candidates.append(resp.payload)

    return {"candidates": candidates}


def score_candidates_node(state: MatcherState):
    """Node: Score candidates based on SKU, Name, and Brand."""
    candidates = state["candidates"]

    # Simple scoring logic (Placeholder)
    best = None
    if candidates:
        best = candidates[0]  # Take first from Brain for now

    return {"best_match": best, "confidence": 0.85 if best else 0.0}


# Build the Graph
workflow = StateGraph(MatcherState)

workflow.add_node("query_brain", query_brain_node)
workflow.add_node("score_candidates", score_candidates_node)

workflow.set_entry_point("query_brain")
workflow.add_edge("query_brain", "score_candidates")
workflow.add_edge("score_candidates", END)

matcher_agent = workflow.compile()
