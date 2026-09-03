# pyright: reportPrivateUsage=false, reportUnusedFunction=false
"""Deterministic validation and byte budgeting for Code Map responses."""

from __future__ import annotations

import json

from contextunity.core.types import JsonDict, JsonValue, is_json_dict

from .constants import _MAX_OUTPUT_BYTES, _MAX_QUERY_DEPTH
from .exceptions import LocalEvidenceInvariantError

_FIXED_LIST_LIMITS = {
    "incomplete_reasons": 4,
    "match_reasons": 8,
}


def as_json_dict(value: object) -> JsonDict:
    """Narrow only JSON-compatible index data before returning it over MCP."""
    if not is_json_dict(value):
        raise LocalEvidenceInvariantError("Code Map returned a non-JSON result")
    return value


def validate_result_bounds(
    value: JsonValue,
    *,
    limit: int,
    _path: tuple[str, ...] = (),
) -> None:
    """Fail closed when an operation violates its own bounded response contract."""
    if isinstance(value, list):
        field = _path[-1] if _path else ""
        list_limit = (
            _MAX_QUERY_DEPTH + 1 if field == "levels" else _FIXED_LIST_LIMITS.get(field, limit)
        )
        if len(value) > list_limit:
            raise LocalEvidenceInvariantError("Code Map operation exceeded its result limit")
        for item in value:
            validate_result_bounds(item, limit=limit, _path=_path)
    elif isinstance(value, dict):
        for key, item in value.items():
            validate_result_bounds(item, limit=limit, _path=(*_path, key))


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


def budget_code_map_result(value: JsonDict, *, item_limit: int) -> JsonDict:
    """Deterministically truncate list tails until the serialized response is bounded."""
    result = json.loads(json.dumps(value, sort_keys=True, separators=(",", ":")))
    if not is_json_dict(result):
        raise LocalEvidenceInvariantError("Code Map returned a non-object result")
    candidates_value = result.get("candidates")
    if isinstance(candidates_value, list):
        candidates = candidates_value
        internal_cursor = result.pop("_continuation_cursor", None)
        if internal_cursor is not None and not isinstance(internal_cursor, str):
            raise LocalEvidenceInvariantError("Discovery continuation context is invalid")
        original_count = len(candidates)
        discovery_budget = min(_MAX_OUTPUT_BYTES, 64 * 1024)
        while len(json.dumps(result, ensure_ascii=False).encode()) > discovery_budget:
            if not candidates:
                raise LocalEvidenceInvariantError("Discovery metadata exceeded its output limit")
            candidates.pop()
        if len(candidates) != original_count:
            result["truncated"] = True
            if candidates:
                from .code_map.index_queries import decode_discovery_cursor, encode_discovery_cursor

                cursor = result.get("next_cursor") or internal_cursor
                try:
                    payload = decode_discovery_cursor(cursor) if isinstance(cursor, str) else {}
                except Exception as error:
                    raise LocalEvidenceInvariantError(
                        "Discovery backend returned an invalid continuation cursor"
                    ) from error
                if not payload:
                    raise LocalEvidenceInvariantError(
                        "Truncated discovery results require a continuation cursor"
                    )
                last = candidates[-1]
                if not isinstance(last, dict):
                    raise LocalEvidenceInvariantError("Discovery candidate is not an object")
                cursor_node_id = last.get("_cursor_node_id")
                raw_reasons = last.get("match_reasons")
                if not isinstance(raw_reasons, list) or not all(
                    isinstance(reason, str) for reason in raw_reasons
                ):
                    raise LocalEvidenceInvariantError("Discovery match reasons are invalid")
                if isinstance(cursor_node_id, int) and not isinstance(cursor_node_id, bool):
                    payload.pop("last_order_tuple", None)
                    payload["last_node_id"] = cursor_node_id
                else:
                    reasons = set(raw_reasons)
                    exactness = (
                        0
                        if "exact_identifier" in reasons
                        else 1
                        if "qualified_identifier" in reasons
                        else 2
                        if "all_terms" in reasons
                        else 3
                    )
                    payload["last_order_tuple"] = [
                        last["bm25_score_micros"],
                        0 if last["source_class"] == "production" else 1,
                        exactness,
                        last["path"],
                        last["line"],
                        last["public_node_id"],
                    ]
                payload["index_fingerprint"] = result["index_fingerprint"]
                result["next_cursor"] = encode_discovery_cursor(payload)
        for candidate in candidates:
            if isinstance(candidate, dict):
                candidate.pop("_cursor_node_id", None)
        return result
    findings_value = result.get("findings")
    if isinstance(findings_value, list) and "outcome" in result:
        findings = findings_value
        original_count = len(findings)
        while len(json.dumps(result, ensure_ascii=False).encode()) > _MAX_OUTPUT_BYTES:
            if not findings:
                raise LocalEvidenceInvariantError(
                    "Removal proof metadata exceeded its output limit"
                )
            findings.pop()
        if len(findings) != original_count:
            result["outcome"] = "truncated"
            result["truncated"] = True
            dimensions = result.get("dimensions")
            if isinstance(dimensions, list):
                for dimension in dimensions:
                    if isinstance(dimension, dict) and dimension.get("finding_count", 0):
                        dimension["status"] = "truncated"
        return result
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
    if omitted.get("result.changed_source_paths", 0):
        result["changed_source_paths_truncated"] = True
    return result
