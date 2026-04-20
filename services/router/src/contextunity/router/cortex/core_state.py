"""LangGraph core state definitions.

This module defines the primary state schemas used across generic graph nodes.

Classes:
    InputState: Base input schema for graph execution.
    AgentState: Primary working state passed between graph nodes.
    OutputState: Standardized output state from graph invocation.

The state flows through the graph as:
    InputState -> AgentState (enriched by nodes) -> OutputState
"""

from __future__ import annotations

from typing import Annotated, Sequence, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.graph.message import add_messages

from contextunity.router.modules.retrieval.rag.models import Citation, RetrievedDoc


def get_last_user_query(messages: Sequence[BaseMessage]) -> str:
    """Extract the text of the last HumanMessage from a list of messages."""
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            content = msg.content
            return content if isinstance(content, str) else str(content)
        # Handle dict format if needed (sometimes used in internal state)
        if isinstance(msg, dict) and msg.get("type") == "human":
            content = msg.get("content", "")
            return content if isinstance(content, str) else str(content)
    return ""


class InputState(TypedDict, total=False):
    """Input state for graph invocation."""

    messages: Sequence[BaseMessage]
    session_id: str
    platform: str

    # Optional feature flags
    enable_suggestions: bool
    suggestions_model: str
    enable_web_search: bool
    enable_rag: bool
    web_allowed_domains: list[str]
    max_web_results: int

    no_results_prompt: str
    rag_system_prompt_override: str
    search_suggestions_prompt_override: str

    # Grounding filter (hard filter for VertexAISearch, e.g., "source_type: ANY('book', 'video')")
    rag_filter: str

    # Output shaping
    citations_output: str
    citations_allowed_types: list[str]

    # Host-provided prompt style
    style_prompt: str


class AgentState(InputState, total=False):
    """Primary execution state for the graph.

    Attributes:
        messages: Conversation messages (managed by LangGraph add_messages reducer)
        session_id: Session identifier for persistence
        platform: Transport origin identifier
        user_query: Current user query being processed
        retrieved_docs: Documents retrieved from configured storage providers
        citations: Formatted citations for the response
        should_retrieve: Whether retrieval is required for this step
        generation_complete: Whether answer generation is complete
        taxonomy_categories: Optional categorization mapping
        taxonomy_concepts: Optional domain concepts mapped from query
        graph_facts: Optional knowledge graph auxiliary facts
    """

    messages: Annotated[Sequence[BaseMessage], add_messages]
    session_id: str
    platform: str
    user_query: str
    user_language: str
    intent: str
    intent_text: str
    ignore_history: bool
    retrieval_queries: list[str]
    retrieved_docs: list[RetrievedDoc]
    citations: list[Citation]
    search_suggestions: list[str]
    enable_suggestions: bool
    suggestions_model: str
    enable_web_search: bool
    web_allowed_domains: list[str]
    max_web_results: int
    should_retrieve: bool
    generation_complete: bool

    # Taxonomy and graph fields for hybrid retrieval
    taxonomy_categories: list[str]
    taxonomy_concepts: list[str]
    graph_facts: list[str]

    # Grounding fields (for vertex_grounding provider)
    grounding_response: str
    grounding_citations: list[Citation]

    no_results_prompt: str
    style_prompt: str
    rag_system_prompt_override: str
    search_suggestions_prompt_override: str


class OutputState(TypedDict):
    """Output state from graph invocation."""

    messages: Sequence[BaseMessage]
    citations: list[Citation]
    search_suggestions: list[str]
