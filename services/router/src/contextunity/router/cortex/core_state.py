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

from typing import Sequence

from langchain_core.messages import BaseMessage, HumanMessage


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
