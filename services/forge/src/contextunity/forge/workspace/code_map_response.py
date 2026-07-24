# pyright: reportPrivateUsage=false, reportUnusedFunction=false
"""Deterministic validation and byte budgeting for Code Map responses."""

from __future__ import annotations

import json

from contextunity.core.types import JsonDict, JsonValue, is_json_dict

from .constants import _MAX_OUTPUT_BYTES, _MAX_QUERY_DEPTH
from .exceptions import LocalEvidenceInvariantError


def _as_json_dict(value: object) -> JsonDict:
    """Narrow only JSON-compatible index data before returning it over MCP."""
    if not is_json_dict(value):
        raise LocalEvidenceInvariantError("Code Map returned a non-JSON result")
    return value


def _validate_result_bounds(
    value: JsonValue,
    *,
    limit: int,
    _path: tuple[str, ...] = (),
) -> None:
    """Fail closed when an operation violates its own bounded response contract."""
    if isinstance(value, list):
        list_limit = _MAX_QUERY_DEPTH + 1 if _path[-1:] == ("levels",) else limit
        if len(value) > list_limit:
            raise LocalEvidenceInvariantError("Code Map operation exceeded its result limit")
        for item in value:
            _validate_result_bounds(item, limit=limit, _path=_path)
    elif isinstance(value, dict):
        for key, item in value.items():
            _validate_result_bounds(item, limit=limit, _path=(*_path, key))


def _list_groups(value: JsonValue, *, prefix: str = "result") -> list[tuple[str, list[JsonValue]]]:
    """Return deterministic mutable list groups for response-byte budgeting."""
    groups: list[tuple[str, list[JsonValue]]] = []
    if isinstance(value, list):
        groups.append((prefix, value))
        for index, item in enumerate(value):
            groups.extend(_list_groups(item, prefix=f"{prefix}[{index}]"))
    elif isinstance(value, dict):
        for key in sorted(value):
            groups.extend(_list_groups(value[key], prefix=f"{prefix}.{key}"))
    return groups


def _budget_code_map_result(value: JsonDict, *, item_limit: int) -> JsonDict:
    """Deterministically truncate list tails until the serialized response is bounded."""
    result = json.loads(json.dumps(value, sort_keys=True, separators=(",", ":")))
    if not is_json_dict(result):
        raise LocalEvidenceInvariantError("Code Map returned a non-object result")
    omitted: JsonDict = {}
    result["byte_limit"] = _MAX_OUTPUT_BYTES
    result["item_limit"] = item_limit
    result["omitted_by_group"] = omitted
    result["continuation_hint"] = None
    while (
        len(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()) > _MAX_OUTPUT_BYTES
    ):
        groups = [(path, group) for path, group in _list_groups(result) if group]
        if not groups:
            raise LocalEvidenceInvariantError("Code Map operation exceeded its output limit")
        path, group = max(groups, key=lambda item: (len(item[1]), item[0]))
        group.pop()
        omitted_count = omitted.get(path, 0)
        omitted[path] = (omitted_count if isinstance(omitted_count, int) else 0) + 1
        result["continuation_hint"] = "narrow the selector, depth, view, or limit"
    result["response_truncated"] = bool(omitted)
    return result
