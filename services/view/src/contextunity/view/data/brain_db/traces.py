"""Trace reading layer."""

from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int, as_json_dict, as_str
from contextunity.core.types import JsonDict

from .helpers import (
    estimate_cost,
    format_row,
    get_db_cursor,
    hours_to_interval,
    is_sqlite,
    limit_clause,
    param_placeholder,
    table_name,
    time_filter,
)

logger = get_contextunit_logger(__name__)

_P = param_placeholder


def get_traces(
    limit: int = 100,
    tenant_id: str | None = None,
    agent_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    graph_name: str | None = None,
    time_range: str | None = None,
) -> list[JsonDict]:
    """Read agent traces from brain.agent_traces with rich filtering."""
    try:
        with get_db_cursor() as cur:
            p = _P()
            tbl = table_name("agent_traces")
            conditions: list[str] = []
            params: list[str | int] = []

            if tenant_id:
                conditions.append(f"tenant_id = {p}")
                params.append(tenant_id)
            if agent_id:
                conditions.append(f"agent_id = {p}")
                params.append(agent_id)
            if session_id:
                conditions.append(f"session_id = {p}")
                params.append(session_id)
            if user_id:
                conditions.append(f"user_id = {p}")
                params.append(user_id)
            if graph_name:
                conditions.append(f"graph_name = {p}")
                params.append(graph_name)

            interval = hours_to_interval(time_range) if time_range else None
            if interval:
                conditions.append(time_filter("created_at", interval))

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            lim = limit_clause(limit, params)

            if is_sqlite():
                query = [
                    "SELECT id, tenant_id, agent_id, session_id, user_id,",
                    "       graph_name, tool_calls, token_usage, timing_ms,",
                    "       security_flags, metadata, created_at",
                    f"FROM {tbl}",
                    where,
                    "ORDER BY created_at DESC",
                    lim,
                ]
            else:
                query = [
                    "SELECT id, tenant_id, agent_id, session_id, user_id,",
                    "       graph_name, tool_calls, token_usage, timing_ms,",
                    "       security_flags,",
                    "       jsonb_build_object(",
                    "           'platform', metadata->'platform',",
                    "           'model_key', metadata->'model_key',",
                    "           'iterations', metadata->'iterations',",
                    "           'message_count', metadata->'message_count',",
                    "           'steps', metadata->'steps'",
                    "       ) as metadata,",
                    "       created_at",
                    f"FROM {tbl}",
                    where,
                    "ORDER BY created_at DESC",
                    lim,
                ]
            cur.execute("\n".join(query), params)
            columns = [col[0] for col in cur.description]
            return [format_row(row, columns) for row in cur.fetchall()]
    except Exception as e:
        logger.warning("Failed to read brain.agent_traces: %s", e)
        return []


def get_trace_by_id(trace_id: str) -> JsonDict | None:
    """Read a single trace by ID."""
    try:
        with get_db_cursor() as cur:
            p = _P()
            tbl = table_name("agent_traces")
            if is_sqlite():
                id_filter = f"CAST(id AS TEXT) = {p}"
            else:
                id_filter = f"id::text = {p}"

            cur.execute(
                f"""
                SELECT id, tenant_id, agent_id, session_id, user_id,
                       graph_name, tool_calls, token_usage, timing_ms,
                       security_flags, metadata, created_at
                FROM {tbl}
                WHERE {id_filter}
                """,
                [trace_id],
            )
            columns = [col[0] for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            return format_row(row, columns)
    except Exception as e:
        logger.warning("Failed to read trace %s: %s", trace_id, e)
        return None


def get_session_traces(session_id: str) -> list[JsonDict]:
    """Get all traces for a session (for session timeline)."""
    return get_traces(limit=200, session_id=session_id)


def get_filter_options() -> dict[str, list[str]]:
    """Get unique values for filter dropdowns (agent_ids, tenants, graphs)."""
    try:
        with get_db_cursor() as cur:
            tbl = table_name("agent_traces")
            result: dict[str, list[str]] = {}
            for col in ("agent_id", "tenant_id", "graph_name", "user_id"):
                query = [
                    "SELECT DISTINCT " + col,
                    f"FROM {tbl}",
                    "WHERE " + col + " IS NOT NULL AND " + col + " != ''",
                    "ORDER BY " + col,
                    "LIMIT 100",
                ]
                cur.execute("\n".join(query))
                result[f"{col}s"] = [as_str(row[0]) for row in cur.fetchall()]
            return result
    except Exception as e:
        logger.warning("Failed to get filter options: %s", e)
        return {"agent_ids": [], "tenant_ids": [], "graph_names": [], "user_ids": []}


def get_trace_stats() -> dict[str, Any]:
    """Get aggregate trace statistics."""
    try:
        with get_db_cursor() as cur:
            tbl = table_name("agent_traces")
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            total = cur.fetchone()[0]

            # By agent — use CAST for SQLite compat
            avg_expr = "CAST(AVG(timing_ms) AS INTEGER)" if is_sqlite() else "AVG(timing_ms)::int"
            cur.execute(
                f"""
                SELECT agent_id, COUNT(*), {avg_expr}
                FROM {tbl}
                GROUP BY agent_id
                ORDER BY COUNT(*) DESC
                """
            )
            by_agent = {}
            for row in cur.fetchall():
                by_agent[row[0]] = {"count": row[1], "avg_timing_ms": row[2] or 0}

            # By graph
            cur.execute(
                f"""
                SELECT graph_name, COUNT(*)
                FROM {tbl}
                GROUP BY graph_name
                ORDER BY COUNT(*) DESC
                """
            )
            by_graph = {row[0]: row[1] for row in cur.fetchall()}

            return {"total": total, "by_agent": by_agent, "by_graph": by_graph}
    except Exception as e:
        logger.warning("Failed to get trace stats: %s", e)
        return {"total": 0, "by_agent": {}, "by_graph": {}}


def estimate_trace_cost(trace: JsonDict) -> float:
    """Estimate USD cost for a single trace."""
    tu = as_json_dict(trace.get("token_usage"))
    meta = as_json_dict(trace.get("metadata"))
    model_key = as_str(meta.get("model_key"))
    return estimate_cost(
        model_key,
        as_int(tu.get("input_tokens")),
        as_int(tu.get("output_tokens")),
    )


def get_related_episodes(trace_id: str) -> list[JsonDict]:
    """Find episodic events linked to a trace by timestamp proximity."""
    try:
        with get_db_cursor() as cur:
            p = _P()
            tbl_ep = table_name("episodic_events")
            tbl_tr = table_name("agent_traces")

            if is_sqlite():
                cur.execute(
                    f"""
                    SELECT e.id, e.tenant_id, e.user_id, e.session_id,
                           e.content, e.metadata, e.created_at
                    FROM {tbl_ep} e
                    JOIN {tbl_tr} t ON t.tenant_id = e.tenant_id
                    WHERE CAST(t.id AS TEXT) = {p}
                      AND ABS(julianday(t.created_at) - julianday(e.created_at)) * 86400 < 2
                    ORDER BY e.created_at DESC
                    """,
                    [trace_id],
                )
            else:
                cur.execute(
                    f"""
                    SELECT e.id, e.tenant_id, e.user_id, e.session_id,
                           e.content, e.metadata, e.created_at
                    FROM {tbl_ep} e
                    JOIN {tbl_tr} t ON t.tenant_id = e.tenant_id
                    WHERE t.id::text = {p}
                      AND (
                        e.metadata->>'trace_id' = {p}
                        OR ABS(EXTRACT(EPOCH FROM (t.created_at - e.created_at))) < 2
                      )
                    ORDER BY e.created_at DESC
                    """,
                    [trace_id, trace_id],
                )
            columns = [col[0] for col in cur.description]
            rows = cur.fetchall()
            episodes: list[JsonDict] = []
            for row in rows:
                episodes.append(format_row(row, columns))
            return episodes
    except Exception as e:
        logger.warning("Failed to read related episodes for trace %s: %s", trace_id, e)
        return []
