"""Trace reading layer."""

from typing import Any

from contextunity.core import get_context_unit_logger
from contextunity.core.config import get_core_config

from .helpers import _estimate_cost, _format_row, _hours_to_interval, get_db_cursor
from .schemas import TraceRow, TraceStats

logger = get_context_unit_logger(__name__)


def get_traces(
    limit: int = 100,
    tenant_id: str | None = None,
    agent_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    graph_name: str | None = None,
    time_range: str | None = None,
) -> list[TraceRow]:
    """Read agent traces from brain.agent_traces with rich filtering."""
    try:
        with get_db_cursor() as cur:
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
                "       security_flags,",
                "       jsonb_build_object(",
                "           'platform', metadata->'platform',",
                "           'model_key', metadata->'model_key',",
                "           'iterations', metadata->'iterations'",
                "       ) as metadata,",
                "       created_at",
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


def get_trace_by_id(trace_id: str) -> TraceRow | None:
    """Read a single trace by ID."""
    try:
        with get_db_cursor() as cur:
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


def get_session_traces(session_id: str) -> list[TraceRow]:
    """Get all traces for a session (for session timeline)."""
    return get_traces(limit=200, session_id=session_id)


def get_filter_options() -> dict[str, list[str]]:
    """Get unique values for filter dropdowns (agent_ids, tenants, graphs)."""
    try:
        with get_db_cursor() as cur:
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


def get_trace_stats() -> TraceStats:
    """Get aggregate trace statistics."""
    try:
        with get_db_cursor() as cur:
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


def get_related_episodes(trace_id: str) -> list[TraceRow]:
    """Find episodic events linked to a trace by timestamp proximity.

    Brain creates episodes at the same moment as traces, but with
    different UUIDs.  We match by tenant + timestamp (< 2 seconds).
    """
    try:
        with get_db_cursor() as cur:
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
    if not trace_id:
        return ""

    config = get_core_config()
    host = config.langfuse_host or "https://cloud.langfuse.com"
    project_id = config.langfuse_project_id or ""

    clean_host = host.rstrip("/")
    if project_id:
        return f"{clean_host}/project/{project_id}/traces?peek={trace_id}"
    return f"{clean_host}/traces?peek={trace_id}"
