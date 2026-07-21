from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import TypeGuard

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | Sequence[JsonValue] | Mapping[str, JsonValue]
type JsonObject = dict[str, JsonValue]


def empty_json_object() -> JsonObject:
    return {}


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _is_object_dict(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)


def normalize_json(value: object) -> JsonValue:
    """Validate an untyped decoder/SQLite value as JSON-compatible data."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if _is_object_list(value):
        return [normalize_json(item) for item in value]
    if _is_object_dict(value):
        normalized: JsonObject = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("code map JSON object keys must be strings")
            normalized[key] = normalize_json(item)
        return normalized
    raise TypeError(f"unsupported code map JSON value: {type(value).__name__}")


def parse_json_object(raw: str) -> JsonObject:
    """Decode one JSON object and reject scalar/array roots."""
    parsed: object = json.loads(raw)
    if not _is_object_dict(parsed):
        raise TypeError("code map JSON root must be an object")
    normalized: JsonObject = {}
    for key, value in parsed.items():
        if not isinstance(key, str):
            raise TypeError("code map JSON object keys must be strings")
        normalized[key] = normalize_json(value)
    return normalized
