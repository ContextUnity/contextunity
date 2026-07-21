"""Security event and tool-call contracts."""

from typing_extensions import TypedDict

# -- Security types ------------------------------------------------------------


class SecurityFlag(TypedDict, total=False):
    """Event emitted by security_guard_node when a tool call is intercepted."""

    event: str
    tool: str


class BlockedToolCall(TypedDict):
    """A tool call that was denied by the security guard."""

    tool: str
    reason: str
    tool_call_id: str | None


class ConfirmToolCall(TypedDict):
    """A tool call that requires human-in-the-loop confirmation."""

    tool: str
    tool_call_id: str | None
    risk: str
    reason: str
