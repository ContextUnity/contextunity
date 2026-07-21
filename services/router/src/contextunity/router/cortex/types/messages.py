"""LangChain message boundary contracts."""

from typing import Protocol, runtime_checkable

from contextunity.core.types import is_json_dict
from langchain_core.messages import BaseMessage
from typing_extensions import TypedDict

# -- LangChain boundary protocols ----------------------------------------------


@runtime_checkable
class MessageRoleContent(Protocol):
    """Message object exposing ``role`` and ``content`` attributes."""

    role: str
    content: object


@runtime_checkable
class MessageDumpable(Protocol):
    """Pydantic v2 ``model_dump`` surface for LangChain messages."""

    def model_dump(self) -> dict[str, object]:
        """Serialize to a plain dict."""
        ...


@runtime_checkable
class LegacyMessageDumpable(Protocol):
    """Pydantic v1 ``dict()`` surface for LangChain messages."""

    def dict(self) -> dict[str, object]:
        """Serialize to a plain dict."""
        ...


def extract_message_content(message: object) -> str:
    """Extract plain-text content from LangChain or dict messages."""
    if isinstance(message, BaseMessage):
        message_content: object = getattr(message, "content", "")
        if isinstance(message_content, str):
            return message_content
        return str(message_content)
    if isinstance(message, MessageRoleContent):
        raw = message.content
        return str(raw) if raw is not None else ""
    if is_json_dict(message):
        content_raw: object = message.get("content", "")
        return str(content_raw) if content_raw is not None else ""
    content_obj: object = getattr(message, "content", None)
    if content_obj is not None:
        return str(content_obj)
    return str(message)


def extract_message_role(message: object) -> str | None:
    """Return role string from attribute-style or dict messages."""
    if isinstance(message, MessageRoleContent):
        return message.role
    if is_json_dict(message):
        role_raw: object = message.get("role")
        return str(role_raw) if role_raw is not None else None
    role_obj: object = getattr(message, "role", None)
    if role_obj is None:
        return None
    return str(role_obj)


def serialize_message_object(message: object) -> object:
    """Convert a LangChain message to a JSON-safe dict when possible."""
    if isinstance(message, MessageDumpable):
        return message.model_dump()
    if isinstance(message, LegacyMessageDumpable):
        return message.dict()
    return message


# -- Message types -------------------------------------------------------------


class MessageDict(TypedDict, total=False):
    """Dict-format message input (alternative to BaseMessage)."""

    role: str
    content: str
