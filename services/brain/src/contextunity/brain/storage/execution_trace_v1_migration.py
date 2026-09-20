"""One-shot conversion of admitted historic execution traces into canonical v1."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from contextunity.core.narrowing import str_list_as_json
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.sdk.execution_trace import terminal_trace_digest
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.types import JsonDict, JsonValue, is_json_dict, is_json_value, is_object_list

from contextunity.brain.payloads.terminal_trace import validate_terminal_trace

_HISTORIC_SCHEMAS = frozenset(
    {
        "contextunity.execution-trace/v1",
        "contextunity.execution-trace/v2",
        "contextunity.execution-trace/v3",
        "contextunity.execution-trace/v4",
        "contextunity.execution-trace/v5",
        "contextunity.execution-trace/v6",
        "contextunity.execution-trace/v7",
        "contextunity.execution-trace/v8",
    }
)
_HISTORIC_OUTCOMES = {
    "completed": "verified_success",
    "execution_error": "failed",
    "security_rejected": "blocked",
}
_CONTROL_DEFAULTS: JsonDict = {
    "node_attempts": 0,
    "failed_node_attempts": 0,
    "model_attempts": 0,
    "failed_model_attempts": 0,
    "tool_attempts": 0,
    "failed_tool_attempts": 0,
    "graph_cycles": 0,
    "contribution_refs": [],
    "invalid_contribution_refs": [],
    "fault_refs": [],
    "effect_receipt_refs": [],
    "effect_receipts": [],
    "fan_in_refs": [],
    "graph_cycle_refs": [],
    "chronos_decisions": [],
    "brain_reads": [],
}


def _decode_json(value: object, *, field: str) -> JsonValue:
    if isinstance(value, str):
        try:
            parsed = json_loads(value)
        except ValueError as exc:
            raise ValueError(f"historic trace {field} is not JSON") from exc
        if is_json_value(parsed):
            return parsed
        raise ValueError(f"historic trace {field} is not JSON")
    if is_json_value(value):
        return value
    raise ValueError(f"historic trace {field} is malformed")


def _json_dict(value: object, *, field: str) -> JsonDict:
    parsed = _decode_json(value, field=field)
    if not is_json_dict(parsed):
        raise ValueError(f"historic trace {field} is not an object")
    return parsed


def _json_list(value: object, *, field: str) -> list[JsonValue]:
    parsed = _decode_json(value, field=field)
    if not is_object_list(parsed) or not all(is_json_value(item) for item in parsed):
        raise ValueError(f"historic trace {field} is not an array")
    return [item for item in parsed if is_json_value(item)]


def _string_list(value: object, *, field: str) -> list[str]:
    values = _json_list(value, field=field)
    if not all(isinstance(item, str) for item in values):
        raise ValueError(f"historic trace {field} has non-string items")
    return [item for item in values if isinstance(item, str)]


def _control_evidence(value: object) -> JsonDict:
    parsed = _json_dict(value, field="control_evidence")
    return {**_CONTROL_DEFAULTS, **parsed}


def _security_codes(value: object) -> list[str]:
    parsed = _decode_json(value, field="security_flags")
    if is_json_dict(parsed):
        codes = parsed.get("codes", [])
        if not is_object_list(codes) or not all(isinstance(code, str) for code in codes):
            raise ValueError("historic trace security codes are malformed")
        return [code for code in codes if isinstance(code, str)]
    if is_object_list(parsed) and all(isinstance(code, str) for code in parsed):
        return [code for code in parsed if isinstance(code, str)]
    raise ValueError("historic trace security flags are malformed")


def _optional_metadata(content: JsonDict, metadata: JsonDict) -> None:
    for key in (
        "registration_hash",
        "plan_id",
        "plan_revision",
        "parent_plan_id",
        "parent_plan_revision",
        "replan_ref",
    ):
        value = metadata.get(key)
        if value is not None:
            content[key] = value


def _optional_string(value: object, *, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"historic trace {field} is malformed")
    return value


def _uuid_identity(value: object, *, field: str) -> str:
    """Normalize only database UUIDs or canonical UUID strings at migration ingress."""
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str):
        try:
            return str(UUID(value))
        except ValueError as exc:
            raise ValueError(f"historic trace {field} is malformed") from exc
    raise ValueError(f"historic trace {field} is malformed")


def convert_historic_execution_trace(row: Mapping[str, object]) -> JsonDict:
    """Convert one admitted predecessor row or raise without partial output."""
    schema_version = row.get("trace_schema_version")
    if schema_version not in _HISTORIC_SCHEMAS:
        raise ValueError("historic trace schema is unsupported")
    metadata = _json_dict(row.get("metadata"), field="metadata")
    tenant_value = row.get("tenant_id")
    project_value = metadata.get("project_id")
    graph_run_value = row.get("graph_run_id")
    if (
        not isinstance(tenant_value, str)
        or not tenant_value
        or not isinstance(project_value, str)
        or not project_value
    ):
        raise ValueError("historic trace lacks a tenant, project, or graph-run identity")
    tenant_id = tenant_value
    project_id = project_value
    graph_run_id = _uuid_identity(graph_run_value, field="graph_run_id")
    terminal_reason = row.get("terminal_reason")
    if not isinstance(terminal_reason, str):
        raise ValueError("historic trace terminal reason is malformed")
    terminal_reason = _HISTORIC_OUTCOMES.get(terminal_reason, terminal_reason)
    trace_value = row.get("id")
    agent_value = row.get("agent_id")
    graph_name_value = row.get("graph_name")
    terminal_status_value = row.get("terminal_status")
    duration_ms = row.get("timing_ms")
    if (
        not isinstance(agent_value, str)
        or not agent_value
        or not isinstance(graph_name_value, str)
        or not graph_name_value
        or not isinstance(terminal_status_value, str)
        or not terminal_status_value
    ):
        raise ValueError("historic trace terminal identity is malformed")
    trace_id = _uuid_identity(trace_value, field="id")
    agent_id = agent_value
    graph_name = graph_name_value
    terminal_status = terminal_status_value
    if isinstance(duration_ms, bool) or not isinstance(duration_ms, int) or duration_ms < 0:
        raise ValueError("historic trace duration is malformed")
    content: JsonDict = {
        "schema_version": "contextunity.execution-trace/v1",
        "trace_id": trace_id,
        "graph_run_id": graph_run_id,
        "tenant_id": tenant_id,
        "agent_id": agent_id,
        "session_id": _optional_string(row.get("session_id"), field="session_id"),
        "user_id": _optional_string(row.get("user_id"), field="user_id"),
        "project_id": project_id,
        "graph_name": graph_name,
        "source_scope_path": terminal_project_scope_path(
            tenant_id=tenant_id, project_id=project_id
        ),
        "terminal_status": terminal_status,
        "terminal_reason": terminal_reason,
        "duration_ms": duration_ms,
        "steps": _json_list(row.get("steps"), field="steps"),
        "usage": _json_dict(row.get("token_usage"), field="token_usage"),
        "prompt_evidence": _json_list(row.get("prompt_evidence"), field="prompt_evidence"),
        "provenance": str_list_as_json(_string_list(row.get("provenance"), field="provenance")),
        "security_flags": str_list_as_json(_security_codes(row.get("security_flags"))),
        "control_evidence": _control_evidence(row.get("control_evidence")),
    }
    final_verdict = _json_dict(row.get("final_verdict"), field="final_verdict")
    if final_verdict:
        content["final_verdict"] = final_verdict
    _optional_metadata(content, metadata)
    content["digest"] = terminal_trace_digest(content)
    return validate_terminal_trace(content)


def converted_trace_columns(trace: JsonDict, *, created_at: object) -> tuple[object, ...]:
    """Return v1 table values in canonical insert-column order."""
    metadata: JsonDict = {
        "project_id": trace["project_id"],
        "source_scope_path": trace["source_scope_path"],
        "registration_hash": trace.get("registration_hash"),
        "plan_id": trace.get("plan_id"),
        "plan_revision": trace.get("plan_revision"),
        "parent_plan_id": trace.get("parent_plan_id"),
        "parent_plan_revision": trace.get("parent_plan_revision"),
        "replan_ref": trace.get("replan_ref"),
    }
    return (
        trace["trace_id"],
        trace["tenant_id"],
        trace["agent_id"],
        trace.get("session_id"),
        trace.get("user_id"),
        trace["graph_name"],
        "[]",
        json_dumps(trace["usage"]),
        trace["duration_ms"],
        json_dumps({"codes": trace["security_flags"]}),
        json_dumps(metadata),
        json_dumps(trace["provenance"]),
        created_at,
        trace["graph_run_id"],
        trace["digest"],
        trace["terminal_status"],
        trace["terminal_reason"],
        trace["schema_version"],
        json_dumps(trace["prompt_evidence"]),
        json_dumps(trace["steps"]),
        json_dumps(trace["control_evidence"]),
        json_dumps(trace.get("final_verdict", {})),
    )


__all__ = ["convert_historic_execution_trace", "converted_trace_columns"]
