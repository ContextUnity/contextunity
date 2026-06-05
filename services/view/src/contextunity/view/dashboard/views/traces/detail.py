"""Trace detail view."""

from __future__ import annotations

import ast
import json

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
from contextunity.core.types import JsonDict, is_json_dict
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from contextunity.view.data import brain_db
from contextunity.view.typing import TemplateContext

logger = get_contextunit_logger(__name__)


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
        if step_usd == 0.0 and tot_tok > 0 and not step.get("is_group"):
            step_usd = brain_db.estimate_trace_cost(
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

        children = as_json_dict_list(step.get("children"))
        if children:
            child_count, child_tokens, child_usd = enrich_steps(children, trace, prompt_versions)

            if step.get("is_group"):
                step_count += child_count - 1
            else:
                step_count += child_count

            step_agg_tokens = max(step_agg_tokens, child_tokens)
            step_agg_usd = max(step_agg_usd, child_usd)

        if step.get("is_group"):
            step["cumulative_tokens"] = step_agg_tokens
            step["cumulative_usd"] = as_float(step.get("cumulative_usd")) or step_agg_usd

        total_steps += step_count
        agg_tokens += step_agg_tokens
        agg_usd += step_agg_usd

    return total_steps, agg_tokens, agg_usd


def walk_flow(steps: list[JsonDict], messages_flow: list[JsonDict]) -> None:
    """Recursively walk the execution tree to reconstruct conversation messages."""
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
                    "label": "User Message / Task",
                    "content": as_str(step.get("args_json")),
                    "icon": "👤",
                }
            )
        elif step_type == "tool_call":
            tool_name = as_str(step.get("tool"), default="tool")
            messages_flow.append(
                {
                    "role": "assistant",
                    "label": f"Tool Call: {tool_name}",
                    "content": as_str(step.get("args_json")),
                    "icon": "🤖",
                }
            )
            if step.get("has_result"):
                res = as_str(step.get("result_json"))
                messages_flow.append(
                    {
                        "role": "tool",
                        "label": f"Tool Result: {tool_name}",
                        "content": res if len(res) < 10000 else res[:10000] + "...",
                        "icon": "⚙️",
                    }
                )
        elif step_type == "assistant":
            messages_flow.append(
                {
                    "role": "assistant",
                    "label": "Assistant Response",
                    "content": as_str(step.get("args_json")),
                    "icon": "🤖",
                }
            )


def trace_detail(request: HttpRequest, trace_id: str) -> HttpResponse:
    """Trace detail view with graph journey, cost estimation, and memory."""
    trace = brain_db.get_trace_by_id(trace_id)

    langfuse_url = ""
    session_traces: list[JsonDict] = []
    cost_usd = 0.0
    journey_steps: list[JsonDict] = []
    related_episodes: list[JsonDict] = []
    related_knowledge: list[JsonDict] = []
    redis_state: JsonDict = {}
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

        tu = as_json_dict(trace.get("token_usage"))
        tu["input_tokens"] = as_int(tu.get("input_tokens"))
        tu["output_tokens"] = as_int(tu.get("output_tokens"))
        tu["total_tokens"] = as_int(tu["input_tokens"]) + as_int(tu["output_tokens"])
        trace["token_usage"] = tu

        cost_usd = as_float(tu.get("total_cost")) or brain_db.estimate_trace_cost(trace)

        meta = as_json_dict(trace.get("metadata"))
        langfuse_url = as_str(meta.get("langfuse_trace_url"))

        trace["model_key"] = as_str(meta.get("model_key"))
        trace["iterations"] = as_int(meta.get("iterations"))
        trace["message_count"] = as_int(meta.get("message_count"))
        trace["platform"] = as_str(meta.get("platform"))
        trace["allowed_tools_list"] = str_list_as_json(as_str_list(meta.get("allowed_tools")))
        trace["denied_tools_list"] = str_list_as_json(as_str_list(meta.get("denied_tools")))
        trace["langfuse_enabled"] = bool(meta.get("langfuse_enabled", True))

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

            total_count, total_tok, total_usd = enrich_steps(nested_steps, trace, prompt_versions)
            trace["total_steps"] = total_count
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

            trace_tu = as_json_dict(trace.get("token_usage"))
            if as_int(trace_tu.get("total_tokens")) == 0 and total_tok > 0:
                trace_tu["total_tokens"] = total_tok
                trace["token_usage"] = trace_tu
            if total_usd > cost_usd:
                cost_usd = total_usd
            trace["cost_usd"] = cost_usd
        else:
            trace["total_steps"] = 0
            trace["nested_steps"] = []

        trace["user_prompt"] = ""
        for tc in as_json_dict_list(trace.get("tool_calls")):
            args = as_json_dict(tc.get("args"))
            sql = as_str(args.get("sql"))
            if sql:
                trace["user_prompt"] = sql[:500]
                break
            query = as_str(args.get("query"))
            if query:
                trace["user_prompt"] = query[:500]
                break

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
        trace["raw_metadata"] = {k: v for k, v in meta.items() if k not in shown_keys}

        related_episodes = brain_db.get_related_episodes(trace_id)
        for ep in related_episodes:
            ep_meta = as_json_dict(ep.get("metadata"))
            for k, v in ep_meta.items():
                if k not in ep:
                    ep[k] = v
            if "event_type" not in ep:
                ep["event_type"] = "episode"
            ep_tcs = as_json_dict_list(ep_meta.get("tool_calls"))
            ep["tool_names"] = (
                ", ".join(as_str(tc.get("tool")) for tc in ep_tcs if as_str(tc.get("tool")))
                if ep_tcs
                else ""
            )

        sid = as_str(trace.get("session_id"))
        tid = as_str(trace.get("tenant_id"), default="default")
        redis_url = getattr(settings, "REDIS_URL", "")
        if sid and tid and redis_url:
            try:
                import redis as _redis

                r = _redis.from_url(redis_url)
                thread_id = f"{tid}:{sid}"
                key = f"checkpoint:dispatcher:{thread_id}:default"
                raw_state = r.get(key)
                if raw_state:
                    state_data = json.loads(str(raw_state))
                    if is_json_dict(state_data):
                        checkpoint = as_json_dict(state_data.get("checkpoint"))
                        redis_state = as_json_dict(checkpoint.get("channel_values"))
            except Exception as e:
                logger.warning("Failed to fetch Redis state for session %s: %s", sid, e)

        related_knowledge = brain_db.get_knowledge_nodes(
            limit=10,
            tenant_id=as_str(trace.get("tenant_id")) or None,
        )

        if sid:
            all_session = brain_db.get_session_traces(sid)
            session_traces = [
                {
                    "id": as_str(t.get("id")),
                    "short_id": as_str(t.get("id"))[:12] + "…",
                    "timing_ms": t.get("timing_ms"),
                    "created_at": t.get("created_at"),
                    "is_current": as_str(t.get("id")) == trace_id,
                }
                for t in all_session
            ]

        messages_flow: list[JsonDict] = []
        msg_count = as_int(trace.get("message_count"))
        nested_for_flow = as_json_dict_list(trace.get("nested_steps"))
        if nested_for_flow:
            walk_flow(nested_for_flow, messages_flow)
        else:
            messages_flow.append(
                {
                    "role": "system",
                    "label": "System Prompt",
                    "content": f"Graph: {as_str(trace.get('graph_name'), default='—')} | "
                    f"Model: {as_str(trace.get('model_key'), default='—')}",
                    "icon": "🔧",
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
                        "icon": "👤",
                    }
                )

            if msg_count > len(messages_flow):
                messages_flow.append(
                    {
                        "role": "assistant",
                        "label": "Final Response",
                        "content": (
                            "(generated response — "
                            f"{as_int(tu.get('output_tokens'))} output tokens)"
                        ),
                        "icon": "🤖",
                    }
                )

        messages_flow_json = json.dumps(messages_flow, ensure_ascii=False, default=str)

        graph_flow: list[str] = []
        seen_tools: set[str] = set()
        for step in journey_steps:
            tool = as_str(step.get("tool"))
            stype = as_str(step.get("type"))
            if tool and stype in ("tool", "tool_call", "assistant") and tool not in seen_tools:
                seen_tools.add(tool)
                graph_flow.append(tool)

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

    context: TemplateContext = {
        "trace": trace,
        "trace_id": trace_id,
        "cost_usd": cost_usd,
        "langfuse_url": langfuse_url,
        "session_traces": session_traces,
        "journey_steps": journey_steps,
        "related_episodes": related_episodes,
        "related_knowledge": related_knowledge,
        "redis_state": redis_state,
        "messages_flow_json": messages_flow_json if trace is not None else "[]",
        "graph_info_json": graph_info_json if trace is not None else "{}",
    }
    return render(request, "dashboard/trace_detail.html", context)
