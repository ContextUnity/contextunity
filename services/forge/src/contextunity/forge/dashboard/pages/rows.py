"""Convert dashboard page context dicts into GridViewSpec table rows."""

from __future__ import annotations

from contextunity.core.narrowing import as_int, as_str
from contextunity.core.types import JsonDict
from grid_view_spec.types.json import JsonObject, JsonValue

from contextunity.forge.dashboard.json_convert import json_object_row, to_json_object, to_json_value
from contextunity.forge.store.agents import AgentRecord

__all__ = [
    "agents_rows",
    "events_rows",
    "knowledge_rows",
    "memory_events_rows",
    "tool_usage_rows",
    "traces_rows",
]


def _optional_json(value: object) -> JsonValue:
    return to_json_value(value) if value is not None else None


def agents_rows(agents: list[AgentRecord]) -> list[JsonObject]:
    rows: list[JsonObject] = []
    for record in agents:
        req = record.request_count or 0
        err = record.error_count or 0
        success = round(100.0 * (req - err) / req) if req else 100
        rows.append(
            json_object_row(
                id=record.agent_id,
                agent_name=record.agent_name or record.agent_id,
                tenant_id=record.tenant_id or "—",
                status=record.status,
                request_count=req,
                error_count=err,
                success_pct=success,
            )
        )
    return rows


def traces_rows(traces: list[JsonDict]) -> list[JsonObject]:
    return [to_json_object(trace) for trace in traces]


def events_rows(events: list[JsonDict]) -> list[JsonObject]:
    rows: list[JsonObject] = []
    for event in events:
        rows.append(
            json_object_row(
                id=as_str(event.get("id")),
                event_type=as_str(event.get("event_type")),
                agent_id=as_str(event.get("agent_id")),
                trace_id=as_str(event.get("trace_id")),
                session_id=as_str(event.get("session_id")),
                created_at=_optional_json(event.get("created_at")),
                content=as_str(event.get("content"))[:120],
            )
        )
    return rows


def memory_events_rows(events: list[JsonDict]) -> list[JsonObject]:
    rows: list[JsonObject] = []
    for event in events:
        rows.append(
            json_object_row(
                id=as_str(event.get("id")),
                data_type=as_str(event.get("data_type")),
                user_id=as_str(event.get("user_id")),
                tenant_id=as_str(event.get("tenant_id")),
                created_at=_optional_json(event.get("created_at")),
                content=as_str(event.get("content"))[:120],
            )
        )
    return rows


def knowledge_rows(nodes: list[JsonDict]) -> list[JsonObject]:
    rows: list[JsonObject] = []
    for node in nodes:
        rows.append(
            json_object_row(
                id=as_str(node.get("id")),
                kind=as_str(node.get("kind")),
                label=as_str(node.get("label") or node.get("name")),
                tenant_id=as_str(node.get("tenant_id")),
            )
        )
    return rows


def tool_usage_rows(tool_usage: JsonDict) -> list[JsonObject]:
    rows: list[JsonObject] = []
    for name, count in tool_usage.items():
        rows.append(json_object_row(tool=as_str(name), count=as_int(count)))
    return rows
