"""Trace views — trace search and detail.

Reads trace data directly from Brain's PostgreSQL schema.
"""

import logging

from django.conf import settings
from django.shortcuts import render

from contextunity.data import brain_db

logger = logging.getLogger(__name__)


def traces_search(request):
    """Search traces from Brain agent_traces table."""
    service = request.GET.get("service", "")
    agent_id_filter = request.GET.get("agent_id", "")
    tenant_filter = request.GET.get("tenant_id", "")
    graph_filter = request.GET.get("graph_name", "")
    user_filter = request.GET.get("user_id", "")
    session_filter = request.GET.get("session_id", "")
    time_range = request.GET.get("range", "7d")

    limit = {"1h": 50, "6h": 50, "24h": 100, "7d": 200, "30d": 500}.get(time_range, 100)

    raw_traces = brain_db.get_traces(
        limit=limit,
        tenant_id=tenant_filter or None,
        agent_id=agent_id_filter or None,
        graph_name=graph_filter or None,
        user_id=user_filter or None,
        session_id=session_filter or None,
        time_range=time_range,
    )

    # Enrich for display
    traces = []
    for t in raw_traces:
        if service and service.lower() not in (t.get("agent_id") or "").lower():
            continue
        t["short_id"] = str(t.get("id", ""))[:12] + "…"
        tools = t.get("tool_calls") or []
        t["tool_count"] = len(tools) if isinstance(tools, list) else 0

        # Pre-compute duration color class
        ms = t.get("timing_ms") or 0
        if ms > 30000:
            t["duration_class"] = "cu-badge-rose"
        elif ms > 10000:
            t["duration_class"] = "cu-badge-amber"
        elif ms > 3000:
            t["duration_class"] = "cu-badge-slate"
        else:
            t["duration_class"] = "cu-badge-emerald"

        # Pre-compute tokens display
        tu = t.get("token_usage") or {}
        inp = int(tu.get("input_tokens") or 0)
        out = int(tu.get("output_tokens") or 0)
        total = inp + out
        t["tokens_display"] = f"{total:,}" if total else ""
        t["tokens_detail"] = f"{inp:,} in / {out:,} out" if total else ""

        # Cost estimation
        meta = t.get("metadata") or {}
        model_key = meta.get("model_key", "")
        t["cost_usd"] = brain_db.estimate_trace_cost(t)
        t["model_key"] = model_key
        t["platform"] = meta.get("platform", "")
        t["iterations"] = meta.get("iterations", 0)

        # Agent display name (contextmed:dispatcher -> Dispatcher)
        agent_id = t.get("agent_id", "")
        t["agent_display"] = (
            agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
        )

        # Tool names summary
        tool_names = [tc.get("tool", "") for tc in tools if tc.get("tool")]
        t["tool_summary"] = ", ".join(tool_names[:3])
        if len(tool_names) > 3:
            t["tool_summary"] += f" +{len(tool_names) - 3}"

        traces.append(t)

    # Get filter options (efficient single query)
    filter_opts = brain_db.get_filter_options()

    context = {
        "traces": traces,
        "service": service,
        "agent_id": agent_id_filter,
        "tenant_id": tenant_filter,
        "graph_name": graph_filter,
        "user_id": user_filter,
        "session_id": session_filter,
        "time_range": time_range,
        "total_traces": len(traces),
        # Dropdown options
        "agent_ids": filter_opts.get("agent_ids", []),
        "tenant_ids": filter_opts.get("tenant_ids", []),
        "graph_names": filter_opts.get("graph_names", []),
        "user_ids": filter_opts.get("user_ids", []),
    }
    return render(request, "dashboard/traces.html", context)


def trace_detail(request, trace_id):
    """Trace detail view with graph journey, cost estimation, and memory."""
    import json as _json

    trace = brain_db.get_trace_by_id(trace_id)

    langfuse_url = ""
    session_traces = []
    cost_usd = 0.0
    journey_steps = []
    related_episodes = []
    related_knowledge = []
    redis_state = {}
    messages_flow_json = "[]"
    graph_info_json = "{}"

    if trace:
        # Pre-compute duration color class
        ms = trace.get("timing_ms") or 0
        if ms > 30000:
            trace["duration_class"] = "cu-badge-rose"
        elif ms > 10000:
            trace["duration_class"] = "cu-badge-amber"
        elif ms > 3000:
            trace["duration_class"] = "cu-badge-slate"
        else:
            trace["duration_class"] = "cu-badge-emerald"

        # Ensure token_usage values are ints
        tu = trace.get("token_usage") or {}
        tu["input_tokens"] = int(tu.get("input_tokens") or 0)
        tu["output_tokens"] = int(tu.get("output_tokens") or 0)
        tu["total_tokens"] = tu["input_tokens"] + tu["output_tokens"]
        trace["token_usage"] = tu

        # Cost estimation
        cost_usd = brain_db.estimate_trace_cost(trace)

        # Model info from metadata
        meta = trace.get("metadata") or {}

        # Langfuse URL — prefer pre-built URL from Router (has correct project_id),
        # then try langfuse_trace_id from metadata, finally fall back to stripped UUID
        langfuse_url = meta.get("langfuse_trace_url", "")
        if not langfuse_url:
            lf_trace_id = meta.get("langfuse_trace_id") or trace_id.replace("-", "")
            langfuse_url = brain_db.get_langfuse_url(lf_trace_id)

        # Extract metadata fields
        trace["model_key"] = meta.get("model_key", "")
        trace["iterations"] = int(meta.get("iterations", 0))
        trace["message_count"] = int(meta.get("message_count", 0))
        trace["platform"] = meta.get("platform", "")
        trace["allowed_tools_list"] = meta.get("allowed_tools", [])
        trace["denied_tools_list"] = meta.get("denied_tools", [])

        # ContextZero / Shield status from security_flags
        sf = trace.get("security_flags") or {}
        trace["shield_enabled"] = bool(sf.get("shield_enabled", False))

        # Agent display name
        agent_id = trace.get("agent_id", "")
        trace["agent_display"] = (
            agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
        )
        trace["agent_service"] = agent_id.split(":")[0] if ":" in agent_id else ""

        # Provenance — ContextUnit data journey labels
        # Stored in metadata.provenance or trace.provenance (list of strings like
        # "contextmed:chat", "router:dispatcher:execute", "sdk:brain_client:log_trace")
        provenance = meta.get("provenance") or trace.get("provenance")
        if isinstance(provenance, list) and provenance:
            trace["provenance"] = provenance
        else:
            trace["provenance"] = None

        # ── Build Graph Journey ──
        # New format: use detailed `steps` from metadata (if present)
        # Fallback: reconstruct from tool_calls for old traces
        meta_steps = meta.get("steps")
        tool_calls = trace.get("tool_calls") or []

        if meta_steps and isinstance(meta_steps, list):
            # ── New detailed steps format ──
            # Each step has: type, content/args/result, tokens, tool, etc.
            # We merge tool_call + tool_result by tool_call_id into unified steps.

            # First pass: index tool_results by tool_call_id for merging
            _result_by_call_id = {}
            for s in meta_steps:
                if s.get("type") == "tool_result" and s.get("tool_call_id"):
                    _result_by_call_id[s["tool_call_id"]] = s

            _seen_call_ids = set()  # track merged tool_results
            step_counter = 0

            for s in meta_steps:
                step_type = s.get("type", "unknown")
                it_num = int(s.get("iteration", 0))

                # Skip tool_results that were merged into their tool_call
                tc_id = s.get("tool_call_id", "")
                if step_type == "tool_result" and tc_id in _seen_call_ids:
                    continue

                step_counter += 1

                if step_type == "system":
                    journey_steps.append(
                        {
                            "num": step_counter,
                            "iteration": it_num,
                            "tool": "System Prompt",
                            "type": "system",
                            "status": "info",
                            "args_summary": str(s.get("content", ""))[:200],
                            "args_json": s.get("content", ""),
                            "result_json": "",
                            "has_result": False,
                            "tokens": 0,
                            "cost_usd": 0,
                            "timing_ms": 0,
                        }
                    )
                elif step_type == "user":
                    journey_steps.append(
                        {
                            "num": step_counter,
                            "iteration": it_num,
                            "tool": "User Request",
                            "type": "user",
                            "status": "info",
                            "args_summary": str(s.get("content", ""))[:200],
                            "args_json": s.get("content", ""),
                            "result_json": "",
                            "has_result": False,
                            "tokens": 0,
                            "cost_usd": 0,
                            "timing_ms": 0,
                        }
                    )
                elif step_type == "assistant":
                    msg_tokens = s.get("tokens") or {}
                    step_tokens = int(
                        (msg_tokens.get("input", 0) or 0) + (msg_tokens.get("output", 0) or 0)
                    )
                    # Cost estimation
                    step_cost_usd = 0.0
                    if step_tokens > 0:
                        step_cost_usd = brain_db.estimate_trace_cost(
                            {
                                "token_usage": {"total_tokens": step_tokens},
                                "metadata": {"model_key": trace.get("model_key")},
                            }
                        )

                    journey_steps.append(
                        {
                            "num": step_counter,
                            "iteration": it_num,
                            "tool": "LLM Response",
                            "type": "assistant",
                            "status": "ok",
                            "args_summary": str(s.get("content", ""))[:200],
                            "args_json": s.get("content", ""),
                            "result_json": "",
                            "has_result": False,
                            "tokens": step_tokens,
                            "cost_usd": step_cost_usd,
                            "timing_ms": int(s.get("timing_ms") or 0),
                        }
                    )
                elif step_type == "tool_call":
                    args = s.get("args") or {}
                    args_parts = []
                    for k, v in args.items():
                        val_str = str(v)
                        if len(val_str) > 80:
                            val_str = val_str[:80] + "…"
                        args_parts.append(f"{k}={val_str}")
                    msg_tokens = s.get("tokens") or {}
                    step_tokens = int(
                        (msg_tokens.get("input", 0) or 0) + (msg_tokens.get("output", 0) or 0)
                    )

                    # Merge with matching tool_result by tool_call_id
                    result_json = ""
                    result_status = "call"
                    result_step = _result_by_call_id.get(tc_id)
                    if result_step:
                        _seen_call_ids.add(tc_id)
                        result_content = result_step.get("result", "")
                        result_status = result_step.get("status", "ok")
                        if result_content:
                            try:
                                parsed = (
                                    _json.loads(result_content)
                                    if isinstance(result_content, str)
                                    else result_content
                                )
                                result_json = _json.dumps(
                                    parsed, indent=2, ensure_ascii=False, default=str
                                )
                            except (ValueError, TypeError):
                                result_json = str(result_content)

                    # Timing: prefer tool_result timing (execution) over tool_call (gap)
                    exec_ms = 0
                    gap_ms = int(s.get("timing_ms") or 0)
                    if result_step:
                        exec_ms = int(result_step.get("timing_ms") or 0)

                    journey_steps.append(
                        {
                            "num": step_counter,
                            "iteration": it_num,
                            "tool": s.get("tool", "unknown"),
                            "type": "tool",
                            "status": result_status,
                            "args_summary": ", ".join(args_parts),
                            "args_json": _json.dumps(
                                args, indent=2, ensure_ascii=False, default=str
                            ),
                            "result_json": result_json,
                            "has_result": bool(result_json),
                            "tokens": step_tokens,
                            "cost_usd": 0,
                            "timing_ms": exec_ms,
                            "gap_ms": gap_ms,
                            "tool_call_id": tc_id,
                        }
                    )
                elif step_type == "tool_result" and tc_id not in _seen_call_ids:
                    # Standalone tool_result (no matching tool_call)
                    result_content = s.get("result", "")
                    result_json = ""
                    if result_content:
                        try:
                            parsed = (
                                _json.loads(result_content)
                                if isinstance(result_content, str)
                                else result_content
                            )
                            result_json = _json.dumps(
                                parsed, indent=2, ensure_ascii=False, default=str
                            )
                        except (ValueError, TypeError):
                            result_json = str(result_content)
                    journey_steps.append(
                        {
                            "num": step_counter,
                            "iteration": it_num,
                            "tool": s.get("tool", "unknown"),
                            "type": "tool",
                            "status": s.get("status", "ok"),
                            "args_summary": f"Result: {str(result_content)[:150]}"
                            if result_content
                            else "",
                            "args_json": "",
                            "result_json": result_json,
                            "has_result": bool(result_json),
                            "tokens": 0,
                            "cost_usd": 0,
                            "timing_ms": int(s.get("timing_ms") or 0),
                            "tool_call_id": tc_id,
                        }
                    )

        # Find first User Request for the summary
        trace["user_query"] = next(
            (s["args_json"] for s in journey_steps if s["type"] == "user"), ""
        )

        # Legacy fallback reconstruction improvement
        if not journey_steps:
            total_steps = max(1, len(tool_calls) // 2) if tool_calls else 0
            cost_per_step = round(cost_usd / total_steps, 6) if total_steps else 0
            tokens_per_step = tu["total_tokens"] // total_steps if total_steps else 0
            timing_per_step = ms // total_steps if total_steps else 0

            step_num = 0
            i = 0
            while i < len(tool_calls):
                tc = tool_calls[i]
                if "status" not in tc:
                    tc["status"] = "call" if "args" in tc else "ok"

                if tc["status"] == "call":
                    step_num += 1
                    args = tc.get("args") or {}
                    tool_name = tc.get("tool", "unknown")

                    args_summary_parts = []
                    for k, v in args.items():
                        val_str = str(v)
                        if len(val_str) > 80:
                            val_str = val_str[:80] + "…"
                        args_summary_parts.append(f"{k}={val_str}")
                    args_summary = ", ".join(args_summary_parts)
                    args_json = _json.dumps(args, indent=2, ensure_ascii=False, default=str)

                    result_status = "pending"
                    result_json = ""
                    result_preview = ""
                    if i + 1 < len(tool_calls):
                        next_tc = tool_calls[i + 1]
                        if next_tc.get("tool") == tool_name and "args" not in next_tc:
                            result_status = next_tc.get("status", "ok")
                            result_data = next_tc.get("result", "")
                            if result_data:
                                if isinstance(result_data, (dict, list)):
                                    result_json = _json.dumps(
                                        result_data,
                                        indent=2,
                                        ensure_ascii=False,
                                        default=str,
                                    )
                                    result_preview = result_json[:200]
                                else:
                                    result_json = str(result_data)
                                    result_preview = result_json[:200]
                            i += 1

                    step = {
                        "num": step_num,
                        "tool": tool_name,
                        "type": "tool_call",
                        "status": result_status,
                        "args_summary": args_summary,
                        "args_json": args_json,
                        "result_json": result_json,
                        "result_preview": result_preview,
                        "has_result": bool(result_json),
                        "tokens": tokens_per_step,
                        "cost_usd": cost_per_step,
                        "timing_ms": timing_per_step,
                        "iteration_num": step_num,
                        "iteration_start": True,
                    }
                    journey_steps.append(step)
                else:
                    step_num += 1
                    journey_steps.append(
                        {
                            "num": step_num,
                            "tool": tc.get("tool", "unknown"),
                            "type": "tool_result",
                            "status": tc.get("status", "ok"),
                            "args_summary": "",
                            "args_json": "",
                            "result_json": _json.dumps(
                                tc.get("result", ""),
                                indent=2,
                                ensure_ascii=False,
                                default=str,
                            )
                            if tc.get("result")
                            else "",
                            "result_preview": str(tc.get("result", ""))[:200],
                            "has_result": bool(tc.get("result")),
                            "tokens": tokens_per_step,
                            "cost_usd": cost_per_step,
                            "timing_ms": timing_per_step,
                            "iteration_num": step_num,
                            "iteration_start": True,
                        }
                    )
                i += 1

        trace["journey_steps"] = journey_steps
        trace["total_steps"] = len(journey_steps)

        # User prompt — extract from first tool call args if available
        trace["user_prompt"] = ""
        for tc in tool_calls:
            args = tc.get("args") or {}
            if "sql" in args:
                trace["user_prompt"] = args["sql"][:500]
                break
            if "query" in args:
                trace["user_prompt"] = args["query"][:500]
                break

        # Keep old tool_calls for backward compat (iteration markers)
        for idx, tc in enumerate(tool_calls):
            tc["index"] = idx + 1

        # Build filtered metadata — only keys NOT already shown elsewhere
        _shown_keys = {
            "model_key",
            "iterations",
            "message_count",
            "platform",
            "allowed_tools",
            "denied_tools",
            "security_flags",
            "steps",
        }
        raw_meta = {k: v for k, v in meta.items() if k not in _shown_keys}
        trace["raw_metadata"] = raw_meta

        # ── Related Memory (Episodic Events) ──
        related_episodes = brain_db.get_related_episodes(trace_id)
        for ep in related_episodes:
            ep_meta = ep.get("metadata") or {}
            # Flatten metadata into top level
            for k, v in ep_meta.items():
                if k not in ep:
                    ep[k] = v
            # Fallback for event_type
            if "event_type" not in ep:
                ep["event_type"] = "episode"
            # Tool call summary
            ep_tcs = ep_meta.get("tool_calls") or []
            ep["tool_names"] = (
                ", ".join(tc.get("tool", "") for tc in ep_tcs if tc.get("tool")) if ep_tcs else ""
            )

        # ── Short-term Memory (Redis State) ──
        sid = trace.get("session_id")
        tid = trace.get("tenant_id", "default")
        if sid and tid:
            try:
                import redis as _redis

                r = _redis.from_url(settings.REDIS_URL)
                # RedisCheckpointSaver prefix is "checkpoint:dispatcher:"
                # Key format: {prefix}{thread_id}:{checkpoint_ns}
                # thread_id: {tenant_id}:{session_id}
                thread_id = f"{tid}:{sid}"
                key = f"checkpoint:dispatcher:{thread_id}:default"
                raw_state = r.get(key)
                if raw_state:
                    state_data = _json.loads(raw_state)
                    # Extract the checkpoint (contains the 'values' which is our state)
                    checkpoint = state_data.get("checkpoint", {})
                    redis_state = checkpoint.get("channel_values", {})
            except Exception as e:
                logger.warning("Failed to fetch Redis state for session %s: %s", sid, e)

        # ── Related Knowledge (Graph Nodes) ──
        related_knowledge = brain_db.get_knowledge_nodes(limit=10, tenant_id=trace.get("tenant_id"))

        # Session timeline (other traces in same session)
        sid = trace.get("session_id")
        if sid:
            all_session = brain_db.get_session_traces(sid)
            session_traces = [
                {
                    "id": str(t.get("id", "")),
                    "short_id": str(t.get("id", ""))[:12] + "…",
                    "timing_ms": t.get("timing_ms"),
                    "created_at": t.get("created_at"),
                    "is_current": str(t.get("id", "")) == trace_id,
                }
                for t in all_session
            ]

        # ── Conversation Flow Reconstruction ──
        # When we have full step data, use it directly; otherwise reconstruct
        messages_flow = []
        msg_count = trace.get("message_count", 0)

        if meta_steps and isinstance(meta_steps, list):
            # Direct mapping from detailed steps
            for step in journey_steps:
                step_type = step.get("type", "")
                it_label = f" (It {step['iteration']})" if step.get("iteration") else ""

                if step_type == "system":
                    messages_flow.append(
                        {
                            "role": "system",
                            "label": f"System Context{it_label}",
                            "content": step.get("args_json", ""),
                            "icon": "🔧",
                        }
                    )
                elif step_type == "user":
                    messages_flow.append(
                        {
                            "role": "user",
                            "label": "User Message / Task",
                            "content": step.get("args_json", ""),
                            "icon": "👤",
                        }
                    )
                elif step_type == "tool":
                    messages_flow.append(
                        {
                            "role": "assistant",
                            "label": f"Tool Call: {step['tool']}{it_label}",
                            "content": step.get("args_json", ""),
                            "icon": "🤖",
                        }
                    )
                    if step.get("has_result"):
                        res = step.get("result_json", "")
                        messages_flow.append(
                            {
                                "role": "tool",
                                "label": f"Tool Result: {step['tool']}{it_label}",
                                "content": res if len(res) < 10000 else res[:10000] + "...",
                                "icon": "⚙️",
                            }
                        )
                elif step_type == "tool_call":
                    messages_flow.append(
                        {
                            "role": "assistant",
                            "label": f"Tool Call: {step['tool']}{it_label}",
                            "content": step.get("args_json", ""),
                            "icon": "🤖",
                        }
                    )
                elif step_type == "tool_result":
                    res = step.get("result_json", "")
                    messages_flow.append(
                        {
                            "role": "tool",
                            "label": f"Tool Result: {step['tool']}{it_label}",
                            "content": res if len(res) < 10000 else res[:10000] + "...",
                            "icon": "⚙️",
                        }
                    )
                elif step_type == "assistant":
                    messages_flow.append(
                        {
                            "role": "assistant",
                            "label": f"Assistant Response{it_label}",
                            "content": step.get("args_json", ""),
                            "icon": "🤖",
                        }
                    )
        else:
            # Legacy reconstruction
            messages_flow.append(
                {
                    "role": "system",
                    "label": "System Prompt",
                    "content": f"Graph: {trace.get('graph_name', '—')} | "
                    f"Model: {trace.get('model_key', '—')} | "
                    f"Allowed tools: {', '.join(trace.get('allowed_tools_list', []) or ['—'])}",
                    "icon": "🔧",
                }
            )

            user_prompt = trace.get("user_prompt", "")
            if user_prompt:
                messages_flow.append(
                    {
                        "role": "user",
                        "label": "User Request",
                        "content": user_prompt,
                        "icon": "👤",
                    }
                )
            elif msg_count > 2:
                messages_flow.append(
                    {
                        "role": "user",
                        "label": "User Request",
                        "content": "(prompt not captured — "
                        + str(msg_count)
                        + " messages exchanged via "
                        + trace.get("platform", "unknown")
                        + ")",
                        "icon": "👤",
                    }
                )

            for step in journey_steps:
                messages_flow.append(
                    {
                        "role": "assistant",
                        "label": f"Tool Call: {step['tool']}",
                        "content": step.get("args_summary", ""),
                        "icon": "🤖",
                    }
                )
                if step.get("has_result"):
                    result_preview = step.get("result_preview", "")
                    messages_flow.append(
                        {
                            "role": "tool",
                            "label": f"Tool Response: {step['tool']}",
                            "content": result_preview if result_preview else "(result returned)",
                            "icon": "⚙️",
                        }
                    )

            if msg_count > len(messages_flow):
                messages_flow.append(
                    {
                        "role": "assistant",
                        "label": "Final Response",
                        "content": f"(generated response — {tu['output_tokens']} output tokens)",
                        "icon": "🤖",
                    }
                )

        messages_flow_json = _json.dumps(messages_flow, ensure_ascii=False, default=str)

        # ── Graph Info for Modal ──
        # Build graph_flow from journey steps: unique ordered node names
        graph_flow = []
        _seen_tools = set()
        for s in journey_steps:
            tool = s.get("tool", "")
            stype = s.get("type", "")
            if tool and stype in ("tool", "tool_call", "assistant") and tool not in _seen_tools:
                _seen_tools.add(tool)
                graph_flow.append(tool)

        graph_info = {
            "name": trace.get("graph_name", "—"),
            "agent_id": trace.get("agent_id", ""),
            "agent_display": trace.get("agent_display", ""),
            "agent_service": trace.get("agent_service", ""),
            "model_key": trace.get("model_key", "—"),
            "iterations": trace.get("iterations", 0),
            "message_count": msg_count,
            "platform": trace.get("platform", ""),
            "allowed_tools": trace.get("allowed_tools_list", []),
            "denied_tools": trace.get("denied_tools_list", []),
            "timing_ms": ms,
            "tokens_total": tu["total_tokens"],
            "graph_flow": graph_flow,
            "shield_enabled": trace.get("shield_enabled", False),
        }
        graph_info_json = _json.dumps(graph_info, ensure_ascii=False, default=str)

    context = {
        "trace": trace,
        "trace_id": trace_id,
        "cost_usd": cost_usd,
        "langfuse_url": langfuse_url,
        "session_traces": session_traces,
        "journey_steps": journey_steps,
        "related_episodes": related_episodes,
        "related_knowledge": related_knowledge,
        "redis_state": redis_state,
        "messages_flow_json": messages_flow_json if trace else "[]",
        "graph_info_json": graph_info_json if trace else "{}",
    }
    return render(request, "dashboard/trace_detail.html", context)
