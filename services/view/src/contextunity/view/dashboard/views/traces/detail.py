"""Trace detail view."""

from contextunity.core import get_contextunit_logger
from django.conf import settings
from django.shortcuts import render

from contextunity.view.data import brain_db

logger = get_contextunit_logger(__name__)


def trace_detail(request, trace_id):
    """Trace detail view with graph journey, cost estimation, and memory.

    Args:
        request (Any): The request payload containing parameters.
        trace_id (Any): The trace id parameter.
    """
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

        # Cost estimation: Prefer the exact cost calculated by Router, fallback to db heuristic
        cost_usd = float(tu.get("total_cost") or brain_db.estimate_trace_cost(trace))

        # Model info from metadata
        meta = trace.get("metadata") or {}

        # Langfuse URL — use pre-built URL from Router (has correct project_id)
        langfuse_url = meta.get("langfuse_trace_url", "")

        # Extract metadata fields
        trace["model_key"] = meta.get("model_key", "")
        trace["iterations"] = int(meta.get("iterations", 0))
        trace["message_count"] = int(meta.get("message_count", 0))
        trace["platform"] = meta.get("platform", "")
        trace["allowed_tools_list"] = meta.get("allowed_tools", [])
        trace["denied_tools_list"] = meta.get("denied_tools", [])
        trace["langfuse_enabled"] = meta.get("langfuse_enabled", True)

        # Shield / PII status from security_flags
        sf = trace.get("security_flags") or {}

        # Provenance — ContextUnit data journey labels
        # Stored in metadata.provenance or _inner_provenance (list of strings like
        # "node:planner", "shield:secrets:read:...", "pii:applied")
        provenance = (
            meta.get("provenance") or meta.get("_inner_provenance") or trace.get("provenance")
        )
        if isinstance(provenance, list) and provenance:
            trace["provenance"] = provenance
        else:
            trace["provenance"] = None

        # Derive security state from security_flags (set by Router)
        prov_list = trace.get("provenance") or []
        trace["shield_enabled"] = bool(sf.get("shield_enabled", False))
        trace["shield_mode"] = sf.get("shield_mode", "passthrough")

        # PII masking: security_flags is authoritative, provenance fallback
        def _prov_pii(p: str) -> bool:
            """prov pii.

            Args:
                p (str): The p parameter.

            Returns:
                bool: True if the operation was successful, False otherwise.
            """
            return isinstance(p, str) and (
                p.startswith("pii:") or p == "privacy:pii_applied" or p.startswith("privacy:pii")
            )

        trace["pii_masking_enabled"] = bool(
            sf.get("pii_masking_enabled") or any(_prov_pii(p) for p in prov_list)
        )
        # Redis checkpoint/cache infrastructure
        trace["redis_enabled"] = bool(sf.get("redis_enabled", False))
        trace["redis_tls"] = bool(sf.get("redis_tls", False))
        trace["redis_encrypted"] = bool(sf.get("redis_encrypted", False))

        # Agent display name
        agent_id = trace.get("agent_id", "")
        trace["agent_display"] = (
            agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
        )
        trace["agent_service"] = agent_id.split(":")[0] if ":" in agent_id else ""

        # Graph shorter display name
        graph_name = trace.get("graph_name", "")
        trace["graph_display"] = graph_name.split(":")[-1] if ":" in graph_name else graph_name

        # ── Walk auto_tracer Steps Tree ──
        nested_steps = meta.get("steps", [])

        # Build prompt_version queue from provenance: {llm_name: [hash1, hash2, ...]}
        _prompt_versions: dict[str, list[str]] = {}
        for prov_entry in trace.get("provenance") or []:
            if isinstance(prov_entry, str) and prov_entry.startswith("prompt:"):
                # Format: prompt:llm_name:hash
                parts = prov_entry.split(":", 2)
                if len(parts) >= 3:
                    llm_name = parts[1]
                    pv = parts[2]
                    if llm_name not in _prompt_versions:
                        _prompt_versions[llm_name] = []
                    _prompt_versions[llm_name].append(pv)

        def enrich_steps(steps):
            """Calculate totals and inject visual helper properties into steps.

            Args:
                steps (Any): The steps parameter.
            """
            import ast
            import json

            total_steps = 0
            agg_tokens = 0
            agg_usd = 0.0

            for s in steps:
                # Ensure 'tool' key exists to prevent Django Template KeyError
                s.setdefault("tool", s.get("node") or s.get("name") or "")

                s["display_name"] = (
                    s.get("tool") or s.get("node") or s.get("name") or s.get("type") or "Unknown"
                )

                if s.get("type") == "assistant":
                    step_tool = s.get("tool")
                    if step_tool and step_tool in _prompt_versions and _prompt_versions[step_tool]:
                        # Pop the first available hash for this LLM name (sequential mapping)
                        s["prompt_version"] = _prompt_versions[step_tool].pop(0)

                # Format JSON strings
                for key in ["args_json", "result_json"]:
                    val_str = s.get(key, "")
                    if val_str and isinstance(val_str, str):
                        try:
                            # Try JSON first
                            val = json.loads(val_str)
                            s[key] = json.dumps(val, indent=2, ensure_ascii=False)
                        except Exception:
                            try:
                                # Try Python repr string
                                val = ast.literal_eval(val_str)
                                s[key] = json.dumps(val, indent=2, ensure_ascii=False)
                            except Exception:
                                pass  # Keep original string

                # Tokens and Costs for UI
                in_tok = s.get("tokens_in", 0)
                out_tok = s.get("tokens_out", 0)
                tok_val = s.get("tokens", 0)
                tot_tok = in_tok + out_tok or int(
                    tok_val if not isinstance(tok_val, dict) else sum((tok_val or {}).values())
                )

                s["tokens"] = tot_tok

                step_usd = s.get("cost_usd", 0.0) or 0.0
                if step_usd == 0.0 and tot_tok > 0 and not s.get("is_group"):
                    step_usd = brain_db.estimate_trace_cost(
                        {
                            "token_usage": {"input_tokens": in_tok, "output_tokens": out_tok},
                            "metadata": {"model_key": s.get("tool") or trace.get("model_key")},
                        }
                    )
                    s["cost_usd"] = step_usd

                step_agg_tokens = tot_tok
                step_agg_usd = step_usd
                step_count = 0 if s.get("ignore") else 1

                if s.get("children"):
                    child_count, child_tokens, child_usd = enrich_steps(s["children"])

                    if s.get("is_group"):
                        step_count += (
                            child_count - 1
                        )  # Groups count as 1 macro step, but we want all their visible children
                    else:
                        step_count += child_count

                    step_agg_tokens = max(step_agg_tokens, child_tokens)
                    step_agg_usd = max(step_agg_usd, child_usd)

                if s.get("is_group"):
                    s["cumulative_tokens"] = step_agg_tokens
                    # Preserve auto-tracer cumulative_usd if present,
                    # else fallback to max(0, child_usd)
                    s["cumulative_usd"] = s.get("cumulative_usd", 0.0) or step_agg_usd

                total_steps += step_count
                agg_tokens += step_agg_tokens
                agg_usd += step_agg_usd

            return total_steps, agg_tokens, agg_usd

        if isinstance(nested_steps, list):
            _seen = set()
            _iters = 1
            for step in nested_steps:
                s_name = step.get("node") or step.get("name") or step.get("tool") or ""
                if s_name:
                    if s_name in _seen:
                        _iters += 1
                        _seen = {s_name}
                    else:
                        _seen.add(s_name)

            trace["iterations"] = max(trace.get("iterations", 0), _iters)

            total_count, total_tok, total_usd = enrich_steps(nested_steps)
            trace["total_steps"] = total_count
            trace["total_tokens"] = total_tok
            trace["total_usd"] = max(cost_usd, total_usd)

            trace["nested_steps"] = nested_steps

            # Extract top-level graph path for provenance display (fallback only)
            # Router now sends full provenance — only use steps if provenance is empty
            if not trace.get("provenance"):
                graph_path = [
                    n.get("node") or n.get("display_name")
                    for n in nested_steps
                    if n.get("is_group")
                ]
                if graph_path:
                    trace["provenance"] = graph_path

            # If token usage was absent, backfill from aggregated total so KPI cards work
            trace["token_usage"] = trace.get("token_usage") or {}
            if trace["token_usage"].get("total_tokens", 0) == 0 and total_tok > 0:
                trace["token_usage"]["total_tokens"] = total_tok
            if total_usd > cost_usd:
                cost_usd = total_usd
            trace["cost_usd"] = cost_usd
        else:
            trace["total_steps"] = 0
            trace["nested_steps"] = []

        # User prompt — extract from first tool call args if available
        trace["user_prompt"] = ""
        tool_calls = trace.get("tool_calls") or []
        for tc in tool_calls:
            args = tc.get("args") or {}
            if "sql" in args:
                trace["user_prompt"] = args["sql"][:500]
                break
            if "query" in args:
                trace["user_prompt"] = args["query"][:500]
                break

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
        redis_url = getattr(settings, "REDIS_URL", "")
        if sid and tid and redis_url:
            try:
                import redis as _redis

                r = _redis.from_url(redis_url)
                thread_id = f"{tid}:{sid}"
                key = f"checkpoint:dispatcher:{thread_id}:default"
                raw_state = r.get(key)
                if raw_state:
                    state_data = _json.loads(str(raw_state))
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
        messages_flow = []
        msg_count = trace.get("message_count", 0)

        def walk_flow(steps):
            """Recursively walk the execution tree to reconstruct conversation messages.

            Args:
                steps (Any): The steps parameter.
            """
            for step in steps:
                if step.get("is_group") and step.get("children"):
                    walk_flow(step["children"])
                    continue

                step_type = step.get("type", "")

                if step_type == "system":
                    messages_flow.append(
                        {
                            "role": "system",
                            "label": "System Context",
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
                elif step_type == "tool_call":
                    messages_flow.append(
                        {
                            "role": "assistant",
                            "label": f"Tool Call: {step.get('tool', 'tool')}",
                            "content": step.get("args_json", ""),
                            "icon": "🤖",
                        }
                    )
                    if step.get("has_result"):
                        res = step.get("result_json", "")
                        messages_flow.append(
                            {
                                "role": "tool",
                                "label": f"Tool Result: {step.get('tool', 'tool')}",
                                "content": res if len(res) < 10000 else res[:10000] + "...",
                                "icon": "⚙️",
                            }
                        )
                elif step_type == "assistant":
                    messages_flow.append(
                        {
                            "role": "assistant",
                            "label": "Assistant Response",
                            "content": step.get("args_json", ""),
                            "icon": "🤖",
                        }
                    )

        if trace.get("nested_steps"):
            walk_flow(trace["nested_steps"])
        else:
            messages_flow.append(
                {
                    "role": "system",
                    "label": "System Prompt",
                    "content": f"Graph: {trace.get('graph_name', '—')} | "
                    f"Model: {trace.get('model_key', '—')}",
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
            "pii_masking_enabled": trace.get("pii_masking_enabled", False),
            "redis_enabled": trace.get("redis_enabled", False),
            "redis_tls": trace.get("redis_tls", False),
            "redis_encrypted": trace.get("redis_encrypted", False),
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
