"""AG-UI tool event definitions.
These events follow the AG-UI protocol specification for tool calls.
See: https://docs.ag-ui.com/llms-full.txt
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NotRequired, TypedDict


class AguiEventDict(TypedDict, total=False):
    """Wire-format envelope for AG-UI tool-call events (serialized to JSON)."""

    type: str
    toolCallId: str
    timestamp: float
    toolName: NotRequired[str]
    args: NotRequired[dict[str, Any]]
    result: NotRequired[Any]
    # ContextUnit extension fields (used by contextunit_mapper)
    tokenId: NotRequired[str | None]
    provenance: NotRequired[list[str]]
    citations: NotRequired[list[dict[str, Any]]]
    metadata: NotRequired[dict[str, Any]]
    data: NotRequired[Any]


@dataclass
class ToolCallStart:
    """Emitted when the agent begins a tool invocation."""

    toolCallId: str
    name: str
    timestamp: float

    def to_dict(self) -> AguiEventDict:
        """Serialize to an ``AguiEventDict`` wire-format envelope."""
        return {
            "type": "ToolCallStart",
            "toolCallId": self.toolCallId,
            "toolName": self.name,
            "timestamp": self.timestamp,
        }


@dataclass
class ToolCallArgs:
    """Carries the resolved arguments for a tool invocation."""

    toolCallId: str
    args: dict[str, Any]
    timestamp: float

    def to_dict(self) -> AguiEventDict:
        """Serialize to an ``AguiEventDict`` wire-format envelope."""
        return {
            "type": "ToolCallArgs",
            "toolCallId": self.toolCallId,
            "args": self.args,
            "timestamp": self.timestamp,
        }


@dataclass
class ToolCallEnd:
    """Marks the end of a tool invocation (before result is available)."""

    toolCallId: str
    timestamp: float

    def to_dict(self) -> AguiEventDict:
        """Serialize to an ``AguiEventDict`` wire-format envelope."""
        return {
            "type": "ToolCallEnd",
            "toolCallId": self.toolCallId,
            "timestamp": self.timestamp,
        }


@dataclass
class ToolCallResult:
    """Carries the return value of a completed tool invocation."""

    toolCallId: str
    result: Any
    timestamp: float

    def to_dict(self) -> AguiEventDict:
        """Serialize to an ``AguiEventDict`` wire-format envelope."""
        return {
            "type": "ToolCallResult",
            "toolCallId": self.toolCallId,
            "result": self.result,
            "timestamp": self.timestamp,
        }


__all__ = ["ToolCallStart", "ToolCallArgs", "ToolCallEnd", "ToolCallResult"]
