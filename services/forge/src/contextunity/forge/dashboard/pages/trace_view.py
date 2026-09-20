"""Pure trace-detail transform functions (ported from Django view detail.py).

No Django, no Redis, no settings — pure dict transforms.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import (
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_str,
    as_str_list,
    json_dict_list_as_json,
    str_list_as_json,
)
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.dashboard.context_types import TraceDetailContext
from contextunity.forge.dashboard.filters import json_script_payload
from contextunity.forge.data.prompt_owner_client import PromptLookupResult

from .trace_execution import (
    graph_flow_for_steps,
    project_graph_first_reads,
    provenance_has_pii,
)

_prov_pii = provenance_has_pii

__all__ = [
    "_prov_pii",
    "build_trace_detail_context",
]

logger = get_contextunit_logger(__name__)


def build_trace_detail_context(
    trace: JsonDict | None,
    trace_id: str,
    *,
    related_conversation_records: list[JsonDict] | None = None,
    related_cells: list[JsonDict] | None = None,
    session_traces: list[JsonDict] | None = None,
    redis_state: JsonDict | None = None,
    prompt_lookups: Mapping[tuple[str, str], PromptLookupResult] | None = None,
    artifact_details: Mapping[str, JsonDict] | None = None,
) -> TraceDetailContext:
    """Build the same context dict Django's trace_detail() produced.

    Data dependencies that Django fetched remotely are supplied
    as keyword parameters (defaulting to empty list / empty dict).

    # TODO(WS-3b): related_conversation_records, session_traces, related_cells stay
    # empty until Brain RPCs for those resources exist.
    """
    _session_traces: list[JsonDict] = session_traces if session_traces is not None else []
    cost_usd = 0.0
    journey_steps: list[JsonDict] = []
    _related_conversation_records: list[JsonDict] = (
        related_conversation_records if related_conversation_records is not None else []
    )
    _related_cells: list[JsonDict] = related_cells if related_cells is not None else []
    _redis_state: JsonDict = redis_state if redis_state is not None else {}
    messages_flow_json = "[]"
    graph_info_json = "{}"

    if trace is not None:
        from contextunity.core.sdk.execution_trace import TERMINAL_TRACE_SCHEMA_V1

        if as_str(trace.get("trace_schema_version")) != TERMINAL_TRACE_SCHEMA_V1:
            raise ValueError("Forge accepts only canonical execution-trace/v1 rows")
        ms = as_int(trace.get("timing_ms"))
        if ms > 30000:
            trace["duration_class"] = "cu-badge-rose"
        elif ms > 10000:
            trace["duration_class"] = "cu-badge-amber"
        elif ms > 3000:
            trace["duration_class"] = "cu-badge-slate"
        else:
            trace["duration_class"] = "cu-badge-emerald"

        from contextunity.forge.dashboard.pages.tokens import apply_resolved_tokens_to_trace

        apply_resolved_tokens_to_trace(trace)
        tu = as_json_dict(trace.get("token_usage"))

        project_graph_first_reads(trace)
        cost_usd = as_int(tu.get("cost_micros")) / 1_000_000

        meta = as_json_dict(trace.get("metadata"))
        trace["model_key"] = as_str(meta.get("model_key"))
        trace["iterations"] = as_int(meta.get("iterations"))
        trace["message_count"] = as_int(meta.get("message_count"))
        trace["platform"] = as_str(meta.get("platform"))
        trace["allowed_tools_list"] = str_list_as_json(as_str_list(meta.get("allowed_tools")))
        trace["denied_tools_list"] = str_list_as_json(as_str_list(meta.get("denied_tools")))

        sf = as_json_dict(trace.get("security_flags"))
        provenance_raw = trace.get("provenance")
        provenance = as_str_list(provenance_raw)
        trace["provenance"] = str_list_as_json(provenance) if provenance else None

        prov_list = as_str_list(trace.get("provenance"))
        trace["shield_enabled"] = bool(sf.get("shield_enabled", False))
        trace["shield_mode"] = as_str(sf.get("shield_mode"), default="passthrough")
        trace["pii_masking_enabled"] = bool(
            sf.get("pii_masking_enabled") or any(_prov_pii(p) for p in prov_list)
        )
        trace["redis_enabled"] = bool(sf.get("redis_enabled", False))
        trace["redis_tls"] = bool(sf.get("redis_tls", False))
        trace["redis_encrypted"] = bool(sf.get("redis_encrypted", False))

        agent_id = as_str(trace.get("agent_id"))
        trace["agent_display"] = (
            agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
        )
        trace["agent_service"] = agent_id.split(":")[0] if ":" in agent_id else ""

        graph_name = as_str(trace.get("graph_name"))
        trace["graph_display"] = graph_name.split(":")[-1] if ":" in graph_name else graph_name

        nested_steps = as_json_dict_list(trace.get("steps"))
        for step in nested_steps:
            if not all(
                isinstance(step.get(field), str) and step[field]
                for field in ("attempt_id", "kind", "name")
            ) or not is_json_dict(step.get("usage")):
                raise ValueError("Forge rejects malformed canonical v1 trace steps")
            for legacy_key in ("tokens", "tokens_in", "tokens_out", "args_json", "result_json"):
                step.pop(legacy_key, None)
            usage = as_json_dict(step.get("usage"))
            step["id"] = as_str(step.get("attempt_id"))
            step["type"] = as_str(step.get("kind"))
            step["tool"] = as_str(step.get("name"))
            step["input_tokens"] = as_int(usage.get("input_tokens"))
            step["output_tokens"] = as_int(usage.get("output_tokens"))
            step["cost_usd"] = as_int(usage.get("cost_micros")) / 1_000_000
            provider_details = as_json_dict(usage.get("provider_details"))
            if provider_details:
                step["provider_usage_details"] = provider_details
            artifact_ref = as_json_dict(step.get("artifact_ref"))
            if artifact_ref:
                artifact_id = as_str(artifact_ref.get("artifact_id"))
                step["artifact_id"] = artifact_id
                step["artifact_capture_state"] = as_str(artifact_ref.get("capture_state"))
                step["artifact_storage_state"] = as_str(artifact_ref.get("storage_state"))
                detail = (
                    artifact_details.get(artifact_id)
                    if artifact_details is not None and artifact_id
                    else None
                )
                if detail is not None:
                    content = as_json_dict(detail.get("content"))
                    if content:
                        step["model_io_detail"] = content
                        step["model_io_request_json"] = json.dumps(
                            as_json_dict_list(content.get("request_parts")),
                            ensure_ascii=False,
                            indent=2,
                        )
                        step["model_io_response_json"] = json.dumps(
                            as_json_dict_list(content.get("response_parts")),
                            ensure_ascii=False,
                            indent=2,
                        )
        if nested_steps:
            trace["total_steps"] = len(nested_steps)
            trace["total_tokens"] = as_int(tu.get("total_tokens"))
            trace["total_usd"] = cost_usd
            trace["nested_steps"] = json_dict_list_as_json(nested_steps)
            if not trace.get("provenance"):
                graph_path = [
                    as_str(n.get("node")) or as_str(n.get("display_name"))
                    for n in nested_steps
                    if n.get("is_group")
                ]
                graph_path = [name for name in graph_path if name]
                if graph_path:
                    trace["provenance"] = str_list_as_json(graph_path)
            trace["cost_usd"] = cost_usd
        else:
            trace["total_steps"] = 0
            trace["nested_steps"] = []

        trace["user_query"] = ""
        trace["user_prompt"] = ""
        prompt_evidence = as_json_dict_list(trace.get("prompt_evidence"))
        for evidence in prompt_evidence:
            if as_str(evidence.get("role")) == "user":
                evidence["redacted_preview"] = USER_PROMPT_REDACTED_PREVIEW
                trace["user_prompt"] = USER_PROMPT_REDACTED_PREVIEW
                trace["user_query"] = trace["user_prompt"]
                break
        trace["prompt_evidence"] = json_dict_list_as_json(prompt_evidence)

        trace["raw_metadata"] = {}
        trace["metadata"] = {}

        # messages_flow
        messages_flow: list[JsonDict] = []
        msg_count = as_int(trace.get("message_count"))
        if prompt_evidence:
            for evidence in prompt_evidence:
                role = as_str(evidence.get("role"), default="user")
                prompt_ref = as_str(evidence.get("prompt_ref"))
                prompt_version = as_str(evidence.get("prompt_version"))
                lookup = (
                    prompt_lookups.get((prompt_ref, prompt_version))
                    if role == "system" and prompt_lookups is not None
                    else None
                )
                content = as_str(evidence.get("redacted_preview"))
                lookup_status = "preview_only"
                if role == "user":
                    content = USER_PROMPT_REDACTED_PREVIEW
                if role == "system" and prompt_ref:
                    lookup_status = lookup.status if lookup is not None else "lookup_required"
                    exact_lookup = (
                        lookup is not None
                        and lookup.prompt_ref == prompt_ref
                        and lookup.prompt_version == prompt_version
                    )
                    if lookup is not None and lookup.status == "resolved" and exact_lookup:
                        content = lookup.content
                    elif lookup is not None and lookup.status == "resolved":
                        lookup_status = "version_mismatch"
                messages_flow.append(
                    {
                        "role": role,
                        "label": "System Prompt" if role == "system" else "User Request",
                        "content": content,
                        "prompt_ref": prompt_ref,
                        "prompt_version": prompt_version,
                        "lookup_status": lookup_status,
                    }
                )
        else:
            messages_flow.append(
                {
                    "role": "system",
                    "label": "System Prompt",
                    "content": f"Graph: {as_str(trace.get('graph_name'), default='—')} | "
                    f"Model: {as_str(trace.get('model_key'), default='—')}",
                }
            )
            if msg_count:
                messages_flow.append(
                    {
                        "role": "user",
                        "label": "User Request",
                        "content": "(prompt not captured — "
                        + str(msg_count)
                        + " messages exchanged)",
                    }
                )
            if msg_count > len(messages_flow):
                messages_flow.append(
                    {
                        "role": "assistant",
                        "label": "Final Response",
                        "content": (
                            f"(generated res — {as_int(tu.get('output_tokens'))} output tokens)"
                        ),
                    }
                )
        messages_flow_json = json_script_payload(messages_flow)

        # graph_info — derive tool flow from nested steps when journey_steps empty
        flow_source = journey_steps or as_json_dict_list(trace.get("nested_steps"))
        graph_flow = graph_flow_for_steps(flow_source)

        graph_info: dict[str, object] = {
            "name": as_str(trace.get("graph_name"), default="—"),
            "agent_id": agent_id,
            "agent_display": as_str(trace.get("agent_display")),
            "agent_service": as_str(trace.get("agent_service")),
            "model_key": as_str(trace.get("model_key"), default="—"),
            "iterations": as_int(trace.get("iterations")),
            "message_count": msg_count,
            "platform": as_str(trace.get("platform")),
            "allowed_tools": trace.get("allowed_tools_list", []),
            "denied_tools": trace.get("denied_tools_list", []),
            "timing_ms": ms,
            "tokens_total": as_int(tu.get("total_tokens")),
            "graph_flow": graph_flow,
            "shield_enabled": bool(trace.get("shield_enabled", False)),
            "pii_masking_enabled": bool(trace.get("pii_masking_enabled", False)),
            "redis_enabled": bool(trace.get("redis_enabled", False)),
            "redis_tls": bool(trace.get("redis_tls", False)),
            "redis_encrypted": bool(trace.get("redis_encrypted", False)),
        }
        graph_info_json = json.dumps(graph_info, ensure_ascii=False, default=str)

    if trace is not None and _session_traces:
        enriched: list[JsonDict] = []
        for row in _session_traces:
            st = dict(row)
            tid = as_str(st.get("id"))
            st["id"] = tid
            st["short_id"] = tid[:12] + "…" if tid else "—"
            st["is_current"] = tid == trace_id
            enriched.append(st)
        _session_traces = enriched

    return {
        "active_nav": "traces",
        "trace": trace,
        "trace_id": trace_id,
        "cost_usd": cost_usd,
        "session_traces": _session_traces,
        "journey_steps": journey_steps,
        "related_conversation_records": _related_conversation_records,
        "related_cells": _related_cells,
        "redis_state": _redis_state,
        "messages_flow_json": messages_flow_json if trace is not None else "[]",
        "graph_info_json": graph_info_json if trace is not None else "{}",
    }
