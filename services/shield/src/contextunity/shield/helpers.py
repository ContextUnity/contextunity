"""Shared typing helpers for Shield gRPC handlers (re-exports and local-only utilities)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from contextunity.core import contextunit_pb2
from contextunity.core.sdk.contextunit import ContextUnit as SdkContextUnit
from contextunity.core.sdk.payload import (
    get_str,
    get_str_list,
    wire_payload_from_message,
)
from contextunity.core.types import ContextUnitPayload, is_object_list, is_object_mapping
from contextunity.shield.exceptions import ShieldValidationError
from google.protobuf.message import Message

__all__ = [
    "ShieldResponseFactory",
    "get_flag",
    "get_positive_int",
    "get_str",
    "require_str_dict",
    "get_str_list",
    "get_supplied_str",
    "payload_str_list",
    "request_payload",
    "struct_to_payload",
]

# The largest accepted version or lifetime; SQLite, Redis, and datetime can all hold it.
_MAX_INT = 2**31 - 1


def struct_to_payload(payload_field: Message) -> ContextUnitPayload:
    """Convert a protobuf ``Struct`` payload field to ``ContextUnitPayload``.

    Raises:
        ShieldValidationError: If the payload holds NaN or an infinite number.
    """
    try:
        return wire_payload_from_message(payload_field)
    except ValueError:
        raise ShieldValidationError("Request payload must contain only finite numbers") from None


def request_payload(request: object) -> ContextUnitPayload:
    """Extract typed payload from a protobuf, SDK, or test-double request."""
    if isinstance(request, contextunit_pb2.ContextUnit):
        return struct_to_payload(request.payload)
    if isinstance(request, SdkContextUnit):
        return dict(request.payload)
    payload = getattr(request, "payload", None)
    if isinstance(payload, Message):
        return struct_to_payload(payload)
    if is_object_mapping(payload):
        return {str(key): value for key, value in payload.items()}
    return {}


def get_positive_int(payload: Mapping[str, object], key: str) -> int | None:
    """Return the optional positive integer ``payload[key]``, or ``None`` when it is absent or null.

    Raises:
        ShieldValidationError: If the value is not a whole number from 1 to ``_MAX_INT``.
    """
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1 <= value <= _MAX_INT or value % 1:
        raise ShieldValidationError(f"{key} must be a positive integer not greater than {_MAX_INT}")
    return int(value)


def get_flag(payload: Mapping[str, object], key: str) -> bool:
    """Return the optional boolean ``payload[key]``, or ``False`` when it is absent or null.

    Raises:
        ShieldValidationError: If the value is not a boolean.
    """
    value = payload.get(key)
    if value is not None and not isinstance(value, bool):
        raise ShieldValidationError(f"{key} must be true or false")
    return value is True


def get_supplied_str(payload: Mapping[str, object], key: str) -> str | None:
    """Return the optional string ``payload[key]``, or ``None`` when it is absent or null.

    An empty string is returned as supplied, so the owner of the value can reject it.

    Raises:
        ShieldValidationError: If the value is not a string.
    """
    value = payload.get(key)
    if value is not None and not isinstance(value, str):
        raise ShieldValidationError(f"{key} must be a string")
    return value


def require_str_dict(payload: Mapping[str, object], key: str) -> dict[str, str]:
    """Return ``payload[key]`` as ``dict[str, str]`` or reject invalid entries."""
    value = payload.get(key)
    if value is None:
        return {}
    if not is_object_mapping(value):
        raise ShieldValidationError(f"'{key}' must be an object with string values.")

    result: dict[str, str] = {}
    for entry_key, entry_value in value.items():
        if not isinstance(entry_key, str) or not isinstance(entry_value, str):
            raise ShieldValidationError(f"'{key}' must contain only string keys and string values.")
        result[entry_key] = entry_value
    return result


def payload_str_list(payload: ContextUnitPayload, key: str) -> list[str]:
    """Return the optional strings ``payload[key]``; one non-empty string counts as a list.

    An absent or null value is an empty list.

    Raises:
        ShieldValidationError: If the value is an empty string, or not a list of strings.
    """
    value = payload.get(key)
    if value is None:
        return []
    if isinstance(value, str) and value:
        return [value]
    entries = get_str_list(payload, key)
    if not is_object_list(value) or len(entries) != len(value):
        raise ShieldValidationError(f"{key} must be a list of strings")
    return entries


class ShieldResponseFactory(Protocol):
    """Build a protobuf ``ContextUnit`` from a response payload mapping."""

    def __call__(self, payload: Mapping[str, object]) -> contextunit_pb2.ContextUnit: ...


def protobuf_response(payload: Mapping[str, object]) -> contextunit_pb2.ContextUnit:
    """Build a protobuf ``ContextUnit`` response from a payload mapping."""
    from google.protobuf.json_format import ParseDict
    from google.protobuf.struct_pb2 import Struct

    struct = Struct()
    _ = ParseDict(dict(payload), struct)
    return contextunit_pb2.ContextUnit(payload=struct)
