"""Message helpers shared across cortex graph nodes."""

from __future__ import annotations

from typing import Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from contextunity.router.cortex.types import MessageDict


def get_last_human_text(messages: Sequence[BaseMessage] | None) -> str:
    """Return the most recent human message text (best-effort)."""
    if not messages:
        return ""
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            content = getattr(msg, "content", "")
            return (content if isinstance(content, str) else str(content)).strip()

        # Some LangGraph / serialized message variants appear as dicts.
        if isinstance(msg, dict) and msg.get("type") == "human":
            content = msg.get("content")
            return (content if isinstance(content, str) else str(content or "")).strip()

    return ""


def format_conversation_history(
    messages: Sequence[BaseMessage | MessageDict] | None,
    *,
    last_n: int = 10,
    max_content_len: int = 500,
    exclude_last: bool = False,
) -> str:
    """Format recent conversation messages as ``Role: content`` lines.

    Args:
        messages: Sequence of LangChain messages or serialised dicts.
        last_n: Number of most recent messages to include.
        max_content_len: Maximum characters per message content.
        exclude_last: If True, exclude the final message (useful when
            the caller already has the current user query separately).

    Returns:
        Newline-joined string of ``User: …`` / ``Assistant: …`` lines.
    """
    if not messages:
        return ""

    window = list(messages)
    if exclude_last and window:
        window = window[:-1]
    window = window[-last_n:]

    parts: list[str] = []
    for msg in window:
        role = _resolve_role(msg)
        content = _resolve_content(msg)
        content = " ".join((content or "").split())  # normalise whitespace
        if content:
            parts.append(f"{role}: {content[:max_content_len]}")
    return "\n".join(parts)


def _resolve_role(msg: BaseMessage | MessageDict) -> str:
    """Determine User/Assistant role from a message object or dict."""
    if isinstance(msg, HumanMessage):
        return "User"
    if isinstance(msg, AIMessage):
        return "Assistant"
    if isinstance(msg, dict):
        return "User" if msg.get("type") == "human" else "Assistant"
    # Fallback via .type attribute (covers other LangChain message subclasses)
    msg_type = getattr(msg, "type", "")
    return "User" if msg_type == "human" else "Assistant"


def _resolve_content(msg: BaseMessage | MessageDict) -> str:
    """Extract text content from a message object or dict."""
    if isinstance(msg, dict):
        raw = msg.get("content", "")
    else:
        raw = getattr(msg, "content", str(msg))
    return raw if isinstance(raw, str) else str(raw or "")
