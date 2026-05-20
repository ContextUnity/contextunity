"""LangGraph state message extraction — last-user-query lookup for node executors."""

from __future__ import annotations

from typing import Sequence

from langchain_core.messages import BaseMessage, HumanMessage


def get_last_user_query(messages: Sequence[BaseMessage]) -> str:
    """Walk *messages* in reverse and return the text of the last ``HumanMessage`` (or dict equivalent)."""
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            content = msg.content
            return content if isinstance(content, str) else str(content)
        # Handle dict format if needed (sometimes used in internal state)
        if isinstance(msg, dict) and msg.get("type") == "human":
            content = msg.get("content", "")
            return content if isinstance(content, str) else str(content)
    return ""
