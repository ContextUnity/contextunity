"""Shared SDK typing aliases.

Centralizes lightweight JSON/payload aliases used across bootstrap, identity,
and streaming helpers to keep contracts consistent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Mapping, Protocol, TypeAlias

from pydantic import BaseModel, ConfigDict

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


# ---- StructData typing -------------------------------------------------------
#
# Recursive JSON-serializable types for integration boundaries.
# Canonical definition — router and brain re-export from here.

type StructDataPrimitive = str | int | float | bool | None
type StructDataValue = StructDataPrimitive | list[StructDataValue] | dict[str, StructDataValue]
type StructData = dict[str, StructDataValue]


def coerce_struct_data(value: object) -> StructDataValue:
    """Best-effort conversion into JSON-serializable StructDataValue.

    Used at integration boundaries where external SDKs return loosely-typed
    Python objects. Intentionally conservative.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        out: StructData = {}
        for k, v in value.items():
            out[str(k)] = coerce_struct_data(v)
        return out
    if isinstance(value, (list, tuple, set)):
        return [coerce_struct_data(v) for v in value]
    # Fallback: stringify unknown objects (keeps JSON serializable)
    return str(value)


# ---- Payload base model -------------------------------------------------------


class StrictPayloadModel(BaseModel):
    """Base model for gRPC payload contracts.

    ``extra='forbid'`` prevents payload injection attacks.
    All service payload models should inherit from this class.
    """

    model_config = ConfigDict(extra="forbid")


# ---- gRPC metadata typing ----------------------------------------------------

GrpcMetadata: TypeAlias = list[tuple[str, str]]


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
    "StructDataPrimitive",
    "StructDataValue",
    "StructData",
    "coerce_struct_data",
    "StrictPayloadModel",
    "GrpcMetadata",
]
