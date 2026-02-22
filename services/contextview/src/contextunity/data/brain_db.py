"""Direct Brain DB reader — reads from Brain's ``brain`` schema.

ContextView and Brain share the same PostgreSQL database.
Django uses ``public`` schema, Brain uses ``brain`` schema.
This module reads Brain data via Django's DB connection with raw SQL.

This is the most reliable way to show Brain data in the dashboard
because it bypasses gRPC and works even when Brain gRPC is not
serving the expected tenant.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.db import connection

logger = logging.getLogger(__name__)

# JSONB columns that Django's cursor returns as raw strings
_JSONB_FIELDS = frozenset(
    {
        "tool_calls",
        "token_usage",
        "security_flags",
        "metadata",
        "struct_data",
    }
)

# ── Cost estimation (USD per 1M tokens, Feb 2026) ──
_COST_TABLE: dict[str, dict[str, float]] = {
    # OpenAI GPT-5 family
    "gpt-5-nano": {"input": 0.05, "output": 0.40},
    "gpt-5-mini": {"input": 0.25, "output": 2.00},
    "gpt-5": {"input": 1.25, "output": 10.00},
    # Anthropic Claude 4.x
    "claude-4.5-haiku": {"input": 1.00, "output": 5.00},
    "claude-4.5-sonnet": {"input": 3.00, "output": 15.00},
    "claude-4.6-sonnet": {"input": 3.00, "output": 15.00},
    # Google Gemini 2.5
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
}


def _parse_jsonb(d: dict[str, Any]) -> dict[str, Any]:
    """Ensure all JSONB fields are Python objects, not raw JSON strings."""
    for key in _JSONB_FIELDS:
        val = d.get(key)
        if isinstance(val, str):
            try:
                d[key] = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                pass
    return d


def _estimate_cost(model_key: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a trace based on model and token counts."""
    if not model_key or (input_tokens == 0 and output_tokens == 0):
        return 0.0
    # Normalize model key: "openai/gpt-4o" → "gpt-4o"
    model_name = model_key.split("/")[-1] if "/" in model_key else model_key
    rates = _COST_TABLE.get(model_name, {})
    if not rates:
        # Try partial match
        for key, val in _COST_TABLE.items():
            if key in model_name:
                rates = val
                break
    if not rates:
        return 0.0
    cost = (input_tokens / 1_000_000) * rates.get("input", 0) + (
        output_tokens / 1_000_000
    ) * rates.get("output", 0)
    return round(cost, 6)


def _hours_to_interval(time_range: str) -> str | None:
    """Convert time range string to Postgres interval."""
    mapping = {"1h": "1 hour", "6h": "6 hours", "24h": "1 day", "7d": "7 days", "30d": "30 days"}
    return mapping.get(time_range)


def _format_row(row: tuple, columns: list[str]) -> dict[str, Any]:
    """Convert a DB row to dict with JSONB parsing."""
    d = dict(zip(columns, row))
    if "id" in d:
        d["id"] = str(d["id"])
    if d.get("created_at"):
        d["created_at"] = d["created_at"].isoformat()
    _parse_jsonb(d)
    return d


# ── Traces ──


def get_traces(
    limit: int = 100,
    tenant_id: str | None = None,
    agent_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    graph_name: str | None = None,
    time_range: str | None = None,
) -> list[dict[str, Any]]:
    """Read agent traces from brain.agent_traces with rich filtering."""
    try:
        with connection.cursor() as cur:
            conditions = []
            params: list[Any] = []

            if tenant_id:
                conditions.append("tenant_id = %s")
                params.append(tenant_id)
            if agent_id:
                conditions.append("agent_id = %s")
                params.append(agent_id)
            if session_id:
                conditions.append("session_id = %s")
                params.append(session_id)
            if user_id:
                conditions.append("user_id = %s")
                params.append(user_id)
            if graph_name:
                conditions.append("graph_name = %s")
                params.append(graph_name)

            interval = _hours_to_interval(time_range) if time_range else None
            if interval:
                conditions.append(f"created_at > now() - interval '{interval}'")

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            params.append(limit)

            query = [
                "SELECT id, tenant_id, agent_id, session_id, user_id,",
                "       graph_name, tool_calls, token_usage, timing_ms,",
                "       security_flags, metadata, provenance, created_at",
                "FROM brain.agent_traces",
                where,
                "ORDER BY created_at DESC",
                "LIMIT %s",
            ]
            cur.execute("\n".join(query), params)
            columns = [col.name for col in cur.description]
            return [_format_row(row, columns) for row in cur.fetchall()]
    except Exception as e:
        logger.warning("Failed to read brain.agent_traces: %s", e)
        return []


def get_trace_by_id(trace_id: str) -> dict[str, Any] | None:
    """Read a single trace by ID."""
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, tenant_id, agent_id, session_id, user_id,
                       graph_name, tool_calls, token_usage, timing_ms,
                       security_flags, metadata, provenance, created_at
                FROM brain.agent_traces
                WHERE id::text = %s
                """,
                [trace_id],
            )
            columns = [col.name for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            return _format_row(row, columns)
    except Exception as e:
        logger.warning("Failed to read trace %s: %s", trace_id, e)
        return None


def get_session_traces(session_id: str) -> list[dict[str, Any]]:
    """Get all traces for a session (for session timeline)."""
    return get_traces(limit=200, session_id=session_id)


# ── Filter options ──


def get_filter_options() -> dict[str, list[str]]:
    """Get unique values for filter dropdowns (agent_ids, tenants, graphs)."""
    try:
        with connection.cursor() as cur:
            result: dict[str, list[str]] = {}
            for col in ("agent_id", "tenant_id", "graph_name", "user_id"):
                query = [
                    "SELECT DISTINCT " + col,
                    "FROM brain.agent_traces",
                    "WHERE " + col + " IS NOT NULL AND " + col + " != ''",
                    "ORDER BY " + col,
                    "LIMIT 100",
                ]
                cur.execute("\n".join(query))
                result[f"{col}s"] = [row[0] for row in cur.fetchall()]
            return result
    except Exception as e:
        logger.warning("Failed to get filter options: %s", e)
        return {"agent_ids": [], "tenant_ids": [], "graph_names": [], "user_ids": []}


# ── Episodic Events ──


def get_episodic_events(
    limit: int = 100,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    """Read episodic events from brain.episodic_events."""
    try:
        with connection.cursor() as cur:
            conditions = []
            params: list[Any] = []
            if tenant_id:
                conditions.append("tenant_id = %s")
                params.append(tenant_id)
            if user_id:
                conditions.append("user_id = %s")
                params.append(user_id)
            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            params.append(limit)

            query = [
                "SELECT id, tenant_id, user_id, session_id,",
                "       content, metadata, created_at",
                "FROM brain.episodic_events",
                where,
                "ORDER BY created_at DESC",
                "LIMIT %s",
            ]
            cur.execute("\n".join(query), params)
            columns = [col.name for col in cur.description]
            return [_format_row(row, columns) for row in cur.fetchall()]
    except Exception as e:
        logger.warning("Failed to read brain.episodic_events: %s", e)
        return []


# ── Stats ──


def get_knowledge_stats(tenant_id: str | None = None) -> dict[str, Any]:
    """Get knowledge node statistics from brain.knowledge_nodes."""
    try:
        with connection.cursor() as cur:
            where = "WHERE tenant_id = %s" if tenant_id else ""
            params = [tenant_id] if tenant_id else []

            query = ["SELECT COUNT(*) FROM brain.knowledge_nodes", where]
            cur.execute("\n".join(query), params)
            total = cur.fetchone()[0]

            query_kind = [
                "SELECT COALESCE(node_kind, 'unknown'), COUNT(*)",
                "FROM brain.knowledge_nodes",
                where,
                "GROUP BY node_kind",
                "ORDER BY COUNT(*) DESC",
            ]
            cur.execute("\n".join(query_kind), params)
            by_kind = {row[0]: row[1] for row in cur.fetchall()}

            query_source = [
                "SELECT COALESCE(source_type, 'unknown'), COUNT(*)",
                "FROM brain.knowledge_nodes",
                where,
                "GROUP BY source_type",
                "ORDER BY COUNT(*) DESC",
            ]
            cur.execute("\n".join(query_source), params)
            by_source = {row[0]: row[1] for row in cur.fetchall()}

            return {"total": total, "by_kind": by_kind, "by_source": by_source}
    except Exception as e:
        logger.warning("Failed to read brain.knowledge_nodes: %s", e)
        return {"total": 0, "by_kind": {}, "by_source": {}}


def get_knowledge_nodes(
    limit: int = 50,
    node_kind: str | None = None,
    tenant_id: str | None = None,
) -> list[dict[str, Any]]:
    """Read knowledge nodes from brain.knowledge_nodes for display."""
    try:
        with connection.cursor() as cur:
            conditions = []
            params: list[Any] = []
            if node_kind:
                conditions.append("node_kind = %s")
                params.append(node_kind)
            if tenant_id:
                conditions.append("tenant_id = %s")
                params.append(tenant_id)

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            params.append(limit)

            query = [
                "SELECT id, node_kind, source_type, title,",
                "       LEFT(content, 200) AS content_preview,",
                "       content AS full_content,",
                "       tenant_id, created_at",
                "FROM brain.knowledge_nodes",
                where,
                "ORDER BY created_at DESC",
                "LIMIT %s",
            ]
            cur.execute("\n".join(query), params)
            columns = [col.name for col in cur.description]
            results = []
            for row in cur.fetchall():
                d = dict(zip(columns, row))
                if d.get("created_at"):
                    d["created_at"] = d["created_at"].isoformat()
                results.append(d)
            return results
    except Exception as e:
        logger.warning("Failed to read brain.knowledge_nodes: %s", e)
        return []


def get_knowledge_node_by_id(node_id: str) -> dict[str, Any] | None:
    """Read a single knowledge node by ID with full content."""
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, node_kind, source_type, title,
                       content, tenant_id, struct_data, created_at
                FROM brain.knowledge_nodes
                WHERE id = %s
                """,
                [node_id],
            )
            columns = [col.name for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            return _format_row(row, columns)
    except Exception as e:
        logger.warning("Failed to read knowledge node %s: %s", node_id, e)
        return None


def get_episode_by_id(episode_id: str) -> dict[str, Any] | None:
    """Read a single episodic event by ID with full content."""
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, tenant_id, user_id, session_id,
                       content, metadata, created_at
                FROM brain.episodic_events
                WHERE id::text = %s
                """,
                [episode_id],
            )
            columns = [col.name for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            return _format_row(row, columns)
    except Exception as e:
        logger.warning("Failed to read episode %s: %s", episode_id, e)
        return None


def get_trace_stats() -> dict[str, Any]:
    """Get aggregate trace statistics."""
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM brain.agent_traces")
            total = cur.fetchone()[0]

            # By agent
            cur.execute(
                """
                SELECT agent_id, COUNT(*), AVG(timing_ms)::int
                FROM brain.agent_traces
                GROUP BY agent_id
                ORDER BY COUNT(*) DESC
                """
            )
            by_agent = {}
            for row in cur.fetchall():
                by_agent[row[0]] = {"count": row[1], "avg_timing_ms": row[2] or 0}

            # By graph
            cur.execute(
                """
                SELECT graph_name, COUNT(*)
                FROM brain.agent_traces
                GROUP BY graph_name
                ORDER BY COUNT(*) DESC
                """
            )
            by_graph = {row[0]: row[1] for row in cur.fetchall()}

            return {"total": total, "by_agent": by_agent, "by_graph": by_graph}
    except Exception as e:
        logger.warning("Failed to get trace stats: %s", e)
        return {"total": 0, "by_agent": {}, "by_graph": {}}


def get_episode_stats(tenant_id: str | None = None) -> dict[str, Any]:
    """Get episodic event statistics."""
    try:
        with connection.cursor() as cur:
            where = "WHERE tenant_id = %s" if tenant_id else ""
            params = [tenant_id] if tenant_id else []

            query = ["SELECT COUNT(*) FROM brain.episodic_events", where]
            cur.execute("\n".join(query), params)
            total = cur.fetchone()[0]

            query = ["SELECT MIN(created_at), MAX(created_at) FROM brain.episodic_events", where]
            cur.execute("\n".join(query), params)
            row = cur.fetchone()
            oldest = row[0].isoformat() if row[0] else None
            newest = row[1].isoformat() if row[1] else None

            return {"total": total, "oldest": oldest, "newest": newest}
    except Exception as e:
        logger.warning("Failed to get episode stats: %s", e)
        return {"total": 0, "oldest": None, "newest": None}


def get_analytics_summary() -> dict[str, Any]:
    """Get rich analytics summary for the dashboard index."""
    try:
        with connection.cursor() as cur:
            # Total traces
            cur.execute("SELECT COUNT(*) FROM brain.agent_traces")
            total_traces = cur.fetchone()[0]

            # Traces in last 24h
            cur.execute(
                "SELECT COUNT(*) FROM brain.agent_traces"
                " WHERE created_at > now() - interval '1 day'"
            )
            traces_24h = cur.fetchone()[0]

            # Traces in last 1h
            cur.execute(
                "SELECT COUNT(*) FROM brain.agent_traces"
                " WHERE created_at > now() - interval '1 hour'"
            )
            traces_1h = cur.fetchone()[0]

            # Average timing
            cur.execute("SELECT AVG(timing_ms)::int FROM brain.agent_traces")
            avg_timing = cur.fetchone()[0] or 0

            # P95 timing
            cur.execute(
                """
                SELECT PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY timing_ms)::int
                FROM brain.agent_traces
                WHERE timing_ms IS NOT NULL
                """
            )
            p95_timing = cur.fetchone()[0] or 0

            # Total tokens (sum from jsonb)
            cur.execute(
                """
                SELECT
                    COALESCE(SUM((token_usage->>'input_tokens')::int), 0),
                    COALESCE(SUM((token_usage->>'output_tokens')::int), 0)
                FROM brain.agent_traces
                """
            )
            tok_row = cur.fetchone()
            total_input_tokens = tok_row[0]
            total_output_tokens = tok_row[1]

            # Tokens in last 24h
            cur.execute(
                """
                SELECT
                    COALESCE(SUM((token_usage->>'input_tokens')::int), 0),
                    COALESCE(SUM((token_usage->>'output_tokens')::int), 0)
                FROM brain.agent_traces
                WHERE created_at > now() - interval '1 day'
                """
            )
            tok24 = cur.fetchone()
            tokens_24h_in = tok24[0]
            tokens_24h_out = tok24[1]

            # Unique sessions
            cur.execute(
                """
                SELECT COUNT(DISTINCT session_id)
                FROM brain.agent_traces
                WHERE session_id IS NOT NULL AND session_id != ''
                """
            )
            unique_sessions = cur.fetchone()[0]

            # Unique users
            cur.execute(
                """
                SELECT COUNT(DISTINCT user_id)
                FROM brain.agent_traces
                WHERE user_id IS NOT NULL AND user_id != ''
                """
            )
            unique_users = cur.fetchone()[0]

            # Tool usage breakdown (top 10)
            cur.execute(
                """
                SELECT tool->>'tool' AS tool_name, COUNT(*)
                FROM brain.agent_traces,
                     jsonb_array_elements(tool_calls) AS tool
                WHERE tool->>'tool' IS NOT NULL AND tool->>'tool' != ''
                GROUP BY tool_name
                ORDER BY COUNT(*) DESC
                LIMIT 10
                """
            )
            tool_usage = {row[0]: row[1] for row in cur.fetchall()}

            # Traces per hour (last 24h, for sparkline)
            cur.execute(
                """
                SELECT date_trunc('hour', created_at) AS hour, COUNT(*)
                FROM brain.agent_traces
                WHERE created_at > now() - interval '1 day'
                GROUP BY hour
                ORDER BY hour
                """
            )
            traces_per_hour = [
                {"hour": row[0].strftime("%H:%M"), "count": row[1]} for row in cur.fetchall()
            ]

            # Error rate (security flags with events)
            cur.execute(
                """
                SELECT COUNT(*)
                FROM brain.agent_traces
                WHERE jsonb_array_length(
                    COALESCE(security_flags->'events', '[]'::jsonb)
                ) > 0
                """
            )
            traces_with_security_events = cur.fetchone()[0]

            return {
                "total_traces": total_traces,
                "traces_24h": traces_24h,
                "traces_1h": traces_1h,
                "avg_timing_ms": avg_timing,
                "p95_timing_ms": p95_timing,
                "total_input_tokens": total_input_tokens,
                "total_output_tokens": total_output_tokens,
                "total_tokens": total_input_tokens + total_output_tokens,
                "tokens_24h_in": tokens_24h_in,
                "tokens_24h_out": tokens_24h_out,
                "tokens_24h_total": tokens_24h_in + tokens_24h_out,
                "unique_sessions": unique_sessions,
                "unique_users": unique_users,
                "tool_usage": tool_usage,
                "traces_per_hour": traces_per_hour,
                "security_event_count": traces_with_security_events,
            }
    except Exception as e:
        logger.warning("Failed to get analytics summary: %s", e)
        return {
            "total_traces": 0,
            "traces_24h": 0,
            "traces_1h": 0,
            "avg_timing_ms": 0,
            "p95_timing_ms": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_tokens": 0,
            "tokens_24h_in": 0,
            "tokens_24h_out": 0,
            "tokens_24h_total": 0,
            "unique_sessions": 0,
            "unique_users": 0,
            "tool_usage": {},
            "traces_per_hour": [],
            "security_event_count": 0,
        }


# ── Agent discovery ──


def discover_agents_from_traces() -> list[dict[str, Any]]:
    """Auto-discover unique agents from brain trace data."""
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT agent_id,
                       graph_name,
                       COUNT(*) AS request_count,
                       AVG(timing_ms)::int AS avg_timing_ms,
                       MAX(created_at) AS last_activity,
                       COUNT(DISTINCT tenant_id) AS tenant_count,
                       COUNT(DISTINCT session_id) AS session_count,
                       MODE() WITHIN GROUP (ORDER BY tenant_id) AS primary_tenant
                FROM brain.agent_traces
                GROUP BY agent_id, graph_name
                ORDER BY COUNT(*) DESC
                """
            )
            agents = []
            for row in cur.fetchall():
                agent_id = row[0]
                graph = row[1]
                count = row[2]
                avg_ms = row[3] or 0
                last_active = row[4]
                tenant_count = row[5]
                session_count = row[6]
                primary_tenant = row[7] or ""

                agents.append(
                    {
                        "agent_id": agent_id,
                        "agent_name": agent_id.split(":")[-1].replace("_", " ").title()
                        if ":" in agent_id
                        else agent_id.replace("_", " ").title(),
                        "tenant_id": primary_tenant,
                        "agent_type": graph or "dispatcher",
                        "status": "active",
                        "request_count": count,
                        "avg_timing_ms": avg_ms,
                        "last_activity": last_active,
                        "tenant_count": tenant_count,
                        "session_count": session_count,
                    }
                )
            return agents
    except Exception as e:
        logger.warning("Failed to discover agents from traces: %s", e)
        return []


def sync_agents_from_traces() -> int:
    """Sync agents from Brain traces into Django Agent model.

    Uses update_or_create to be idempotent.
    Returns number of agents synced.
    """
    from contextunity.models import Agent

    discovered = discover_agents_from_traces()
    synced = 0
    for agent_data in discovered:
        _, created = Agent.objects.update_or_create(
            agent_id=agent_data["agent_id"],
            defaults={
                "agent_name": agent_data["agent_name"],
                "tenant_id": agent_data.get("tenant_id", ""),
                "agent_type": agent_data["agent_type"],
                "status": agent_data["status"],
                "request_count": agent_data["request_count"],
                "last_activity": agent_data["last_activity"],
            },
        )
        synced += 1
    return synced


def estimate_trace_cost(trace: dict[str, Any]) -> float:
    """Estimate USD cost for a single trace."""
    tu = trace.get("token_usage") or {}
    meta = trace.get("metadata") or {}
    model_key = meta.get("model_key", "")
    return _estimate_cost(
        model_key,
        int(tu.get("input_tokens") or 0),
        int(tu.get("output_tokens") or 0),
    )


def get_related_episodes(trace_id: str) -> list[dict[str, Any]]:
    """Find episodic events linked to a trace by timestamp proximity.

    Brain creates episodes at the same moment as traces, but with
    different UUIDs.  We match by tenant + timestamp (< 2 seconds).
    """
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT e.id, e.tenant_id, e.user_id, e.session_id,
                       e.content, e.metadata, e.created_at
                FROM brain.episodic_events e
                JOIN brain.agent_traces t ON t.tenant_id = e.tenant_id
                WHERE t.id::text = %s
                  AND (
                    e.metadata->>'trace_id' = %s
                    OR ABS(EXTRACT(EPOCH FROM (t.created_at - e.created_at))) < 2
                  )
                ORDER BY e.created_at DESC
                """,
                [trace_id, trace_id],
            )
            columns = [col.name for col in cur.description]
            rows = cur.fetchall()
            episodes = []
            for row in rows:
                d = _format_row(row, columns)
                episodes.append(d)
            return episodes
    except Exception as e:
        logger.warning("Failed to read related episodes for trace %s: %s", trace_id, e)
        return []


def get_langfuse_url(trace_id: str) -> str:
    """Build Langfuse URL for a trace (if configured)."""
    import os

    if not trace_id:
        return ""

    host = os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com")
    project_id = os.environ.get("LANGFUSE_PROJECT_ID", "")

    clean_host = host.rstrip("/")
    if project_id:
        return f"{clean_host}/project/{project_id}/traces?peek={trace_id}"
    return f"{clean_host}/traces?peek={trace_id}"
