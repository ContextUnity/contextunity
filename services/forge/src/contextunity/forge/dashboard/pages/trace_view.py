"""Pure trace-detail transform functions (ported from Django view detail.py).

No Django, no Redis, no settings — pure dict transforms.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Mapping

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import (
    as_float,
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_str,
    as_str_list,
    json_dict_list_as_json,
    str_list_as_json,
)
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.context_types import TraceDetailContext
from contextunity.forge.dashboard.filters import json_script_payload
from contextunity.forge.data.prompt_owner_client import PromptLookupResult

from .cost import estimate_trace_cost

__all__ = [
    "_prov_pii",
    "_format_step_json_fields",
    "_step_token_total",
    "enrich_steps",
    "walk_flow",
    "build_trace_detail_context",
]

logger = get_contextunit_logger(__name__)


# ---------------------------------------------------------------------------
# Pure helpers (ported verbatim)
# ---------------------------------------------------------------------------


def _prov_pii(prov_entry: str) -> bool:
    return (
        prov_entry.startswith("pii:")
        or prov_entry == "privacy:pii_applied"
        or prov_entry.startswith("privacy:pii")
    )


def _format_step_json_fields(step: JsonDict) -> None:
    for key in ("args_json", "result_json"):
        val_str = as_str(step.get(key))
        if not val_str:
            continue
        try:
            val = json.loads(val_str)
            step[key] = json.dumps(val, indent=2, ensure_ascii=False)
        except Exception:
            try:
                val = ast.literal_eval(val_str)
                step[key] = json.dumps(val, indent=2, ensure_ascii=False)
            except Exception:
                pass


def _step_token_total(step: JsonDict) -> int:
    in_tok = as_int(step.get("tokens_in"))
    out_tok = as_int(step.get("tokens_out"))
    tok_val = step.get("tokens")
    if in_tok or out_tok:
        return in_tok + out_tok
    if isinstance(tok_val, dict):
        tok_dict = as_json_dict(tok_val)
        return sum(as_int(v) for v in tok_dict.values())
    return as_int(tok_val)


def enrich_steps(
    steps: list[JsonDict],
    trace: JsonDict,
    prompt_versions: dict[str, list[str]],
    *,
    estimate_missing_cost: bool = True,
) -> tuple[int, int, float]:
    """Calculate totals and inject visual helper properties into steps."""
    total_steps = 0
    agg_tokens = 0
    agg_usd = 0.0
    model_key = as_str(trace.get("model_key"))
    for step in steps:
        step.setdefault("tool", as_str(step.get("node")) or as_str(step.get("name")))
        step["display_name"] = (
            as_str(step.get("tool"))
            or as_str(step.get("node"))
            or as_str(step.get("name"))
            or as_str(step.get("type"))
            or "Unknown"
        )
        if as_str(step.get("type")) == "assistant":
            step_tool = as_str(step.get("tool"))
            tool_versions = prompt_versions.get(step_tool)
            if step_tool and tool_versions:
                step["prompt_version"] = tool_versions.pop(0)
        _format_step_json_fields(step)
        tot_tok = _step_token_total(step)
        step["tokens"] = tot_tok
        step_usd = as_float(step.get("cost_usd"))
        if estimate_missing_cost and step_usd == 0.0 and tot_tok > 0 and not step.get("is_group"):
            step_usd = estimate_trace_cost(
                {
                    "token_usage": {
                        "input_tokens": as_int(step.get("tokens_in")),
                        "output_tokens": as_int(step.get("tokens_out")),
                    },
                    "metadata": {"model_key": as_str(step.get("tool")) or model_key},
                }
            )
            step["cost_usd"] = step_usd
        step_agg_tokens = tot_tok
        step_agg_usd = step_usd
        step_count = 0 if step.get("ignore") else 1
        preset_cum = as_int(step.get("cumulative_tokens")) if step.get("is_group") else 0
        children = as_json_dict_list(step.get("children"))
        if children:
            child_count, child_tokens, child_usd = enrich_steps(
                children,
                trace,
                prompt_versions,
                estimate_missing_cost=estimate_missing_cost,
            )
            if step.get("is_group"):
                step_count += child_count - 1
            else:
                step_count += child_count
            step_agg_tokens = max(step_agg_tokens, child_tokens, preset_cum)
            step_agg_usd = max(step_agg_usd, child_usd)
        elif preset_cum:
            step_agg_tokens = max(step_agg_tokens, preset_cum)
        if step.get("is_group"):
            step["cumulative_tokens"] = max(step_agg_tokens, preset_cum)
            step["cumulative_usd"] = max(
                as_float(step.get("cumulative_usd")),
                step_agg_usd,
            )
        total_steps += step_count
        agg_tokens += step_agg_tokens
        agg_usd += step_agg_usd
    return total_steps, agg_tokens, agg_usd


def walk_flow(steps: list[JsonDict], messages_flow: list[JsonDict]) -> None:
    """Recursively walk the exec tree to reconstruct conversation messages."""
    for step in steps:
        if step.get("is_group"):
            children = as_json_dict_list(step.get("children"))
            if children:
                walk_flow(children, messages_flow)
            continue
        step_type = as_str(step.get("type"))
        if step_type == "system":
            messages_flow.append(
                {
                    "role": "system",
                    "label": "System Context",
                    "content": as_str(step.get("args_json")),
                    "icon": "🔧",
                }
            )
        elif step_type == "user":
            messages_flow.append(
                {
                    "role": "user",
                    "label": "User msg / Task",
                    "content": as_str(step.get("args_json")),
                }
            )
        elif step_type == "tool_call":
            tool_name = as_str(step.get("tool"), default="tool")
            messages_flow.append(
                {
                    "role": "assistant",
                    "label": f"Tool Call: {tool_name}",
                    "content": as_str(step.get("args_json")),
                }
            )
            if step.get("has_result"):
                res = as_str(step.get("result_json"))
                messages_flow.append(
                    {
                        "label": f"Tool Result: {tool_name}",
                        "content": res if len(res) < 10000 else res[:10000] + "...",
                    }
                )
        elif step_type == "assistant":
            messages_flow.append(
                {
                    "role": "assistant",
                    "label": "Assistant Response",
                    "content": as_str(step.get("args_json")),
                }
            )


# ---------------------------------------------------------------------------
# Main context builder (replaces Django's trace_detail() body)
# ---------------------------------------------------------------------------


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

        trace_schema_version = as_str(trace.get("trace_schema_version"), default="legacy_v0")
        is_execution_trace = trace_schema_version in {
            "contextunity.execution-trace/v1",
            "contextunity.execution-trace/v2",
            "contextunity.execution-trace/v3",
            "contextunity.execution-trace/v4",
            "contextunity.execution-trace/v5",
            "contextunity.execution-trace/v6",
        }
        if is_execution_trace:
            cost_usd = as_int(tu.get("cost_micros")) / 1_000_000
        else:
            cost_usd = as_float(tu.get("total_cost")) or estimate_trace_cost(trace)

        meta = as_json_dict(trace.get("metadata"))
        trace["model_key"] = as_str(meta.get("model_key"))
        trace["iterations"] = as_int(meta.get("iterations"))
        trace["message_count"] = as_int(meta.get("message_count"))
        trace["platform"] = as_str(meta.get("platform"))
        trace["allowed_tools_list"] = str_list_as_json(as_str_list(meta.get("allowed_tools")))
        trace["denied_tools_list"] = str_list_as_json(as_str_list(meta.get("denied_tools")))

        sf = as_json_dict(trace.get("security_flags"))
        provenance_raw = (
            meta.get("provenance") or meta.get("_inner_provenance") or trace.get("provenance")
        )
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
        if is_execution_trace:
            for step in nested_steps:
                usage = as_json_dict(step.get("usage"))
                step["id"] = as_str(step.get("attempt_id"))
                step["type"] = as_str(step.get("kind"))
                step["tool"] = as_str(step.get("name"))
                step["tokens_in"] = as_int(usage.get("input_tokens"))
                step["tokens_out"] = as_int(usage.get("output_tokens"))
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
        elif not nested_steps:
            nested_steps = as_json_dict_list(meta.get("steps"))
        prompt_versions: dict[str, list[str]] = {}
        for prov_entry in prov_list:
            if prov_entry.startswith("prompt:"):
                parts = prov_entry.split(":", 2)
                if len(parts) >= 3:
                    llm_name = parts[1]
                    pv = parts[2]
                    prompt_versions.setdefault(llm_name, []).append(pv)

        if nested_steps:
            seen: set[str] = set()
            iters = 1
            for step in nested_steps:
                s_name = (
                    as_str(step.get("node")) or as_str(step.get("name")) or as_str(step.get("tool"))
                )
                if s_name:
                    if s_name in seen:
                        iters += 1
                        seen = {s_name}
                    else:
                        seen.add(s_name)
            trace["iterations"] = max(as_int(trace.get("iterations")), iters)
            total_count, total_tok, total_usd = enrich_steps(
                nested_steps,
                trace,
                prompt_versions,
                estimate_missing_cost=not is_execution_trace,
            )
            trace["total_steps"] = total_count
            if is_execution_trace:
                # Brain's terminal root usage is the sole total authority. Step
                # values remain a Graph Journey presentation, never a fallback
                # or reconciliation input for a v1 trace.
                trace["total_tokens"] = as_int(tu.get("total_tokens"))
                trace["total_usd"] = cost_usd
            else:
                trace["total_tokens"] = total_tok
                trace["total_usd"] = max(cost_usd, total_usd)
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
            if not is_execution_trace:
                trace_tu = as_json_dict(trace.get("token_usage"))
                if as_int(trace_tu.get("total_tokens")) == 0 and total_tok > 0:
                    trace_tu["total_tokens"] = total_tok
                    trace["token_usage"] = trace_tu
                trace["total_tokens"] = as_int(trace.get("total_tokens")) or total_tok
                if total_usd > cost_usd:
                    cost_usd = total_usd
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

        shown_keys = frozenset(
            {
                "model_key",
                "iterations",
                "message_count",
                "platform",
                "allowed_tools",
                "denied_tools",
                "security_flags",
                "steps",
            }
        )
        trace["raw_metadata"] = (
            {} if is_execution_trace else {k: v for k, v in meta.items() if k not in shown_keys}
        )

        # messages_flow
        messages_flow: list[JsonDict] = []
        msg_count = as_int(trace.get("message_count"))
        nested_for_flow = as_json_dict_list(trace.get("nested_steps"))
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
        elif nested_for_flow and not is_execution_trace:
            walk_flow(nested_for_flow, messages_flow)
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
        graph_flow: list[str] = []
        seen_tools: set[str] = set()

        def _collect_graph_flow(steps: list[JsonDict]) -> None:
            for step in steps:
                tool = as_str(step.get("tool"))
                stype = as_str(step.get("type"))
                if tool and stype in ("tool", "tool_call", "assistant") and tool not in seen_tools:
                    seen_tools.add(tool)
                    graph_flow.append(tool)
                children = as_json_dict_list(step.get("children"))
                if children:
                    _collect_graph_flow(children)

        flow_source = journey_steps or as_json_dict_list(trace.get("nested_steps"))
        _collect_graph_flow(flow_source)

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
