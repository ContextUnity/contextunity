"""Wire projections shared by Router Brain trace tools."""

from __future__ import annotations

from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue, is_json_dict

from contextunity.router.modules.tools.schemas import ToolCallSummary, TotalTokenUsage


def _tool_calls_wire(calls: list[ToolCallSummary]) -> list[dict[str, object]]:
    return [dict(tc) for tc in calls]


def _steps_wire(steps: list[JsonDict] | None) -> list[dict[str, object]]:
    """Serialize Graph Journey steps for Brain/view (UUID/datetime safe)."""
    if not steps:
        return []

    from contextunity.core.types import is_object_dict, is_object_list

    from contextunity.router.service.security import sanitize_for_struct

    def _walk(span: object) -> dict[str, object] | None:
        if not is_object_dict(span):
            return None
        out: dict[str, object] = {}
        for key, value in span.items():
            if key == "children" and is_object_list(value):
                children = [child for item in value if (child := _walk(item)) is not None]
                out[key] = children
            else:
                out[key] = sanitize_for_struct(value)
        return out

    wired: list[dict[str, object]] = []
    for step in steps:
        item = _walk(dict(step))
        if item is not None:
            wired.append(item)
    return wired


def _trace_metadata(
    *,
    metadata: JsonDict | None,
    model_key: str,
    platform: str,
    iterations: int,
    message_count: int,
    steps: list[JsonDict] | None,
) -> JsonDict:
    from contextunity.core.types import is_json_value

    from contextunity.router.service.security import sanitize_for_struct

    wire: JsonDict = {}
    if metadata:
        for key, value in metadata.items():
            # Steps are supplied from the tracer below; avoid caller-provided duplicates.
            if key == "steps":
                continue
            sanitized = sanitize_for_struct(value)
            if is_json_value(sanitized):
                wire[key] = sanitized

    if "model_key" not in wire:
        wire["model_key"] = model_key
    if "platform" not in wire:
        wire["platform"] = platform
    if "iterations" not in wire:
        wire["iterations"] = iterations
    if "message_count" not in wire:
        wire["message_count"] = message_count

    step_wire = _steps_wire(steps)
    if step_wire:
        steps_wire: list[JsonValue] = []
        for step in step_wire:
            if is_json_dict(step):
                steps_wire.append(step)
        if steps_wire:
            wire["steps"] = steps_wire

    return wire


def _token_usage_json(usage: TotalTokenUsage) -> JsonDict:
    raw = dict(usage)
    return raw if is_json_dict(raw) else {}


def _conversation_record_metadata(
    *,
    agent_id: str,
    trace_id: str,
    user_query: str,
    final_answer: str,
    tool_calls: list[ToolCallSummary],
    token_usage: TotalTokenUsage,
    timing_ms: int,
    platform: str,
    iterations: int,
) -> JsonDict:
    tc = tool_calls or []
    total_tokens = token_usage.get("input_tokens", 0) + token_usage.get("output_tokens", 0)
    wire: ContextUnitPayload = {
        "event_type": "agent_execution",
        "agent_id": agent_id,
        "trace_id": trace_id,
        "status": "completed",
        "user_query": user_query[:2000],
        "final_answer": final_answer[:2000],
        "tool_calls": _tool_calls_wire(tc),
        "token_usage": _token_usage_json(token_usage),
        "duration_ms": timing_ms,
        "tokens_used": total_tokens,
        "platform": platform,
        "iterations": iterations,
    }
    return wire if is_json_dict(wire) else {}


__all__ = [
    "_conversation_record_metadata",
    "_steps_wire",
    "_token_usage_json",
    "_tool_calls_wire",
    "_trace_metadata",
]
