"""Shared typing helpers for Shield gRPC handlers (re-exports and local-only utilities)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from contextunity.core import contextunit_pb2
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.contextunit import ContextUnit as SdkContextUnit
from contextunity.core.sdk.payload import (
    get_bool,
    get_int,
    get_str,
    get_str_list,
    wire_payload_from_message,
    wire_payload_from_proto_unit,
)
from contextunity.core.types import ContextUnitPayload, is_json_dict, is_object_mapping
from google.protobuf.message import Message

__all__ = [
    "ShieldResponseFactory",
    "get_bool",
    "get_int",
    "get_str",
    "get_str_dict",
    "require_str_dict",
    "get_str_list",
    "request_payload",
    "struct_to_payload",
]


def struct_to_payload(payload_field: Message) -> ContextUnitPayload:
    """Convert a protobuf ``Struct`` payload field to ``ContextUnitPayload``."""
    return wire_payload_from_message(payload_field)


def request_payload(request: object) -> ContextUnitPayload:
    """Extract typed payload from a protobuf, SDK, or test-double request."""
    if isinstance(request, contextunit_pb2.ContextUnit):
        return wire_payload_from_proto_unit(request)
    if isinstance(request, SdkContextUnit):
        return dict(request.payload)
    payload = getattr(request, "payload", None)
    if isinstance(payload, Message):
        return wire_payload_from_message(payload)
    if is_object_mapping(payload):
        return {str(key): value for key, value in payload.items()}
    return {}


def get_str_dict(payload: Mapping[str, object], key: str) -> dict[str, str]:
    """Return ``payload[key]`` as ``dict[str, str]`` (string keys and values only)."""
    value = payload.get(key)
    if not is_json_dict(value):
        return {}
    result: dict[str, str] = {}
    for entry_key, entry_value in value.items():
        if isinstance(entry_value, str):
            result[entry_key] = entry_value
    return result


def require_str_dict(payload: Mapping[str, object], key: str) -> dict[str, str]:
    """Return ``payload[key]`` as ``dict[str, str]`` or reject invalid entries."""
    value = payload.get(key)
    if value is None:
        return {}
    if not is_object_mapping(value):
        raise SecurityError(
            code="validation_failed",
            message=f"'{key}' must be an object with string values.",
        )

    result: dict[str, str] = {}
    for entry_key, entry_value in value.items():
        if not isinstance(entry_key, str) or not isinstance(entry_value, str):
            raise SecurityError(
                code="validation_failed",
                message=f"'{key}' must contain only string keys and string values.",
            )
        result[entry_key] = entry_value
    return result


def payload_str_list(payload: ContextUnitPayload, key: str) -> list[str]:
    """Return a list of strings from payload, accepting either list or scalar string."""
    value = payload.get(key)
    if isinstance(value, str) and value:
        return [value]
    return get_str_list(payload, key)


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
