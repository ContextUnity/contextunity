"""Core (vendor-agnostic) agent state models.

During migration, `contextunity.brain.cortex.state` continues to define the LangGraph
TypedDict state used in production. This module introduces Pydantic-based state
models to support stronger validation and deterministic normalization in the new
framework layout.
"""

from __future__ import annotations

from typing import Any, Sequence, TypeAlias

from langchain_core.messages import BaseMessage, HumanMessage

GraphState: TypeAlias = dict[str, Any]
"""Universal runtime state alias for graph execution (brain domain)."""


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


__all__ = ["get_last_user_query", "GraphState"]
