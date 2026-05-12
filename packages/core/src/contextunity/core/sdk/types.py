"""Shared SDK typing aliases.

Centralizes lightweight JSON/payload aliases used across bootstrap, identity,
and streaming helpers to keep contracts consistent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Mapping, Protocol, TypeAlias

if TYPE_CHECKING:
    from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
    from contextunity.core.tokens import ContextToken


JsonPrimitive: TypeAlias = str | int | float | bool | None
JsonValue: TypeAlias = JsonPrimitive | dict[str, "JsonValue"] | list["JsonValue"]
JsonDict: TypeAlias = dict[str, JsonValue]

ToolPayload: TypeAlias = dict[str, object]
ToolResult: TypeAlias = dict[str, object]
PromptMap: TypeAlias = Mapping[str, object]

WorkerSchedule: TypeAlias = dict[str, object]
WorkerBindings: TypeAlias = dict[str, list[WorkerSchedule]]

TokenProviderFactory: TypeAlias = Callable[[], "ContextToken"]


class ToolHandler(Protocol):
    """Protocol for unified federated tool execution handlers."""

    def __call__(
        self,
        tool_name: str,
        args: dict[str, object],
        auth_ctx: "FederatedToolCallContext",
    ) -> dict[str, object]: ...


__all__ = [
    "JsonPrimitive",
    "JsonValue",
    "JsonDict",
    "ToolPayload",
    "ToolResult",
    "PromptMap",
    "WorkerSchedule",
    "WorkerBindings",
    "TokenProviderFactory",
    "ToolHandler",
]
