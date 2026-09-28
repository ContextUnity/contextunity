"""Canonical v1 terminal Execution Trace digesting."""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256

from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.sdk.provider_usage import MAX_PROVIDER_USAGE_VALUE
from contextunity.core.sdk.types import TerminalTraceContentWire, TerminalTraceWire
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict, is_object_list

TERMINAL_TRACE_SCHEMA_V1 = "contextunity.execution-trace/v1"
_REQUIRED_STRING_FIELDS = (
    "trace_id",
    "graph_run_id",
    "tenant_id",
    "agent_id",
    "project_id",
    "graph_name",
    "source_scope_path",
)


def validate_terminal_trace_content(content: Mapping[str, object]) -> JsonDict:
    """Validate the Core-owned v1 writer boundary before dispatch or digesting."""
    if content.get("schema_version") != TERMINAL_TRACE_SCHEMA_V1:
        raise ValueError("terminal trace schema must be execution-trace/v1")
    if any(not isinstance(content.get(field), str) or not content[field] for field in _REQUIRED_STRING_FIELDS):
        raise ValueError("terminal trace identity and source scope are required")
    if not is_object_dict(content.get("control_evidence")):
        raise ValueError("terminal trace root control evidence is required")
    if not is_object_list(content.get("steps")) or not is_object_dict(content.get("usage")):
        raise ValueError("terminal trace steps and usage are required")
    parsed = json_loads(json_dumps({key: value for key, value in content.items() if key != "digest"}, sort_keys=True))
    if not is_json_dict(parsed):
        raise ValueError("terminal trace content is invalid")
    return parsed


def _semantic_digest_content(content: Mapping[str, object]) -> JsonDict:
    """Normalize wire strings and admitted integers to one provider counter shape."""
    parsed = validate_terminal_trace_content(content)
    steps = parsed.get("steps")
    if not is_object_list(steps):
        raise ValueError("terminal trace digest steps are invalid")
    for step in steps:
        if not is_object_dict(step):
            raise ValueError("terminal trace digest step is invalid")
        usage = step.get("usage")
        if not is_object_dict(usage):
            raise ValueError("terminal trace digest usage is invalid")
        details = usage.get("provider_details")
        if details is None:
            continue
        if not is_object_dict(details):
            raise ValueError("terminal trace provider details are invalid")
        values = details.get("values")
        if not is_object_dict(values):
            raise ValueError("terminal trace provider values are invalid")
        normalized: dict[str, int] = {}
        for key, value in values.items():
            if isinstance(value, str) and value.isascii() and value.isdecimal():
                counter = int(value)
            elif isinstance(value, int) and not isinstance(value, bool):
                counter = value
            else:
                raise ValueError("terminal trace provider counter wire is invalid")
            if counter < 0 or counter > MAX_PROVIDER_USAGE_VALUE:
                raise ValueError("terminal trace provider counter wire is invalid")
            normalized[key] = counter
        details["values"] = normalized
    return parsed


def terminal_trace_digest(content: Mapping[str, object]) -> str:
    """Return the semantic SHA-256 digest of a closed terminal v1 payload."""
    return sha256(
        json_dumps(
            _semantic_digest_content(content),
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def terminal_trace_with_digest(content: TerminalTraceContentWire) -> TerminalTraceWire:
    """Attach the canonical semantic SHA-256 digest to closed trace content."""
    _ = validate_terminal_trace_content(content)
    return {**content, "digest": terminal_trace_digest(content)}


__all__ = [
    "TERMINAL_TRACE_SCHEMA_V1",
    "terminal_trace_digest",
    "terminal_trace_with_digest",
    "validate_terminal_trace_content",
]
