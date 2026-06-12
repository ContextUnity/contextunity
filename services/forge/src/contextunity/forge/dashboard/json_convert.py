"""Convert dashboard values to grid-view-spec JsonObject / JsonValue."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core.types import is_json_dict, is_object_list, is_object_tuple
from grid_view_spec.types.json import JsonObject, JsonValue

__all__ = ["json_object_row", "object_list", "to_json_object", "to_json_value"]


def object_list(raw: object) -> list[object]:
    if is_object_list(raw):
        return raw
    return []


def to_json_value(value: object) -> JsonValue:
    """Coerce a dashboard value into a JSON-serializable grid JsonValue."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if is_json_dict(value):
        return to_json_object(value)
    if is_object_list(value):
        return tuple(to_json_value(item) for item in value)
    if is_object_tuple(value):
        return tuple(to_json_value(item) for item in value)
    return str(value)


def to_json_object(mapping: Mapping[str, object]) -> JsonObject:
    """Build a JsonObject from a loose string-keyed mapping."""
    return {key: to_json_value(val) for key, val in mapping.items()}


def json_object_row(**fields: JsonValue) -> JsonObject:
    """Construct one table row with explicit JSON-safe fields."""
    return dict(fields)
