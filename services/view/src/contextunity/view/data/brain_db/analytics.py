"""Analytics and dashboard summary layer."""

import json

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.sdk.payload import get_int, get_json_dict_list, get_str
from contextunity.core.types import JsonDict, JsonValue

from .helpers import get_db_cursor, is_sqlite, table_name

logger = get_contextunit_logger(__name__)


def _empty_analytics() -> JsonDict:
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
        "total_cost": 0.0,
        "cost_24h_total": 0.0,
    }


def _extract_json_int(val: object, key: str) -> int:
    """Extract an integer from a JSON string (for SQLite where there's no ->>)."""
    if val is None:
        return 0
    if isinstance(val, str):
        if not val:
            return 0
        try:
            data = json.loads(val)
        except json.JSONDecodeError:
            return 0
    else:
        data = val
    payload = as_json_dict(data)
    return get_int(payload, key, 0)


def get_analytics_summary() -> JsonDict:
    """Get rich analytics summary for the dashboard index."""
    try:
        tbl = table_name("agent_traces")
        sqlite = is_sqlite()

        with get_db_cursor() as cur:
            # Total traces
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            total_traces = cur.fetchone()[0]

            if total_traces == 0:
                return _empty_analytics()

            # Traces in last 24h
            if sqlite:
                cur.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE created_at > datetime('now', '-1 day')"
                )
            else:
                cur.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE created_at > now() - interval '1 day'"
                )
            traces_24h = cur.fetchone()[0]

            # Traces in last 1h
            if sqlite:
                cur.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE created_at > datetime('now', '-1 hour')"
                )
            else:
                cur.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE created_at > now() - interval '1 hour'"
                )
            traces_1h = cur.fetchone()[0]

            # Average timing
            if sqlite:
                cur.execute(f"SELECT CAST(AVG(timing_ms) AS INTEGER) FROM {tbl}")
            else:
                cur.execute(f"SELECT AVG(timing_ms)::int FROM {tbl}")
            avg_timing = cur.fetchone()[0] or 0

            # P95 timing — SQLite doesn't have PERCENTILE_CONT
            if sqlite:
                # Approximate P95: skip top 5% of rows ordered by timing
                cur.execute(
                    f"""
                    SELECT timing_ms FROM {tbl}
                    WHERE timing_ms IS NOT NULL
                    ORDER BY timing_ms ASC
                    LIMIT 1
                    OFFSET (SELECT CAST(COUNT(*) * 0.95 AS INTEGER)
                            FROM {tbl} WHERE timing_ms IS NOT NULL)
                    """
                )
                row = cur.fetchone()
                p95_timing = row[0] if row else 0
            else:
                cur.execute(
                    f"""
                    SELECT PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY timing_ms)::int
                    FROM {tbl}
                    WHERE timing_ms IS NOT NULL
                    """
                )
                p95_timing = cur.fetchone()[0] or 0

            # Total tokens
            if sqlite:
                cur.execute(f"SELECT token_usage FROM {tbl}")
                total_input_tokens = 0
                total_output_tokens = 0
                for row in cur.fetchall():
                    total_input_tokens += _extract_json_int(row[0], "input_tokens")
                    total_output_tokens += _extract_json_int(row[0], "output_tokens")
            else:
                cur.execute(
                    f"""
                    SELECT
                        COALESCE(SUM((token_usage->>'input_tokens')::numeric::int), 0),
                        COALESCE(SUM((token_usage->>'output_tokens')::numeric::int), 0)
                    FROM {tbl}
                    """
                )
                tok_row = cur.fetchone()
                total_input_tokens = tok_row[0]
                total_output_tokens = tok_row[1]

            # Tokens in last 24h
            if sqlite:
                cur.execute(
                    f"SELECT token_usage FROM {tbl} WHERE created_at > datetime('now', '-1 day')"
                )
                tokens_24h_in = 0
                tokens_24h_out = 0
                for row in cur.fetchall():
                    tokens_24h_in += _extract_json_int(row[0], "input_tokens")
                    tokens_24h_out += _extract_json_int(row[0], "output_tokens")
            else:
                cur.execute(
                    f"""
                    SELECT
                        COALESCE(SUM((token_usage->>'input_tokens')::numeric::int), 0),
                        COALESCE(SUM((token_usage->>'output_tokens')::numeric::int), 0)
                    FROM {tbl}
                    WHERE created_at > now() - interval '1 day'
                    """
                )
                tok24 = cur.fetchone()
                tokens_24h_in = tok24[0]
                tokens_24h_out = tok24[1]

            # Unique sessions
            cur.execute(
                f"""
                SELECT COUNT(DISTINCT session_id)
                FROM {tbl}
                WHERE session_id IS NOT NULL AND session_id != ''
                """
            )
            unique_sessions = cur.fetchone()[0]

            # Unique users
            cur.execute(
                f"""
                SELECT COUNT(DISTINCT user_id)
                FROM {tbl}
                WHERE user_id IS NOT NULL AND user_id != ''
                """
            )
            unique_users = cur.fetchone()[0]

            # Tool usage breakdown (top 10)
            if sqlite:
                # SQLite has no jsonb_array_elements — parse in Python
                cur.execute(f"SELECT tool_calls FROM {tbl} WHERE tool_calls IS NOT NULL")
                tool_counts: dict[str, int] = {}
                for row in cur.fetchall():
                    try:
                        raw_tools = row[0]
                        if isinstance(raw_tools, str):
                            tools = as_json_dict_list(json.loads(raw_tools))
                        else:
                            tools = as_json_dict_list(raw_tools)
                        for tool in tools:
                            name = get_str(tool, "tool")
                            if name:
                                tool_counts[name] = tool_counts.get(name, 0) + 1
                    except (json.JSONDecodeError, TypeError):
                        pass
                tool_usage = dict(sorted(tool_counts.items(), key=lambda x: -x[1])[:10])
            else:
                cur.execute(
                    f"""
                    SELECT tool->>'tool' AS tool_name, COUNT(*)
                    FROM {tbl},
                         jsonb_array_elements(tool_calls) AS tool
                    WHERE tool->>'tool' IS NOT NULL AND tool->>'tool' != ''
                    GROUP BY tool_name
                    ORDER BY COUNT(*) DESC
                    LIMIT 10
                    """
                )
                tool_usage = {row[0]: row[1] for row in cur.fetchall()}

            # Traces per hour (last 24h, for sparkline)
            traces_per_hour: list[JsonValue]
            if sqlite:
                cur.execute(
                    f"""
                    SELECT strftime('%H:00', created_at) AS hour, COUNT(*)
                    FROM {tbl}
                    WHERE created_at > datetime('now', '-1 day')
                    GROUP BY hour
                    ORDER BY hour
                    """
                )
                traces_per_hour = [
                    {"hour": as_str(row[0]), "count": as_int(row[1])} for row in cur.fetchall()
                ]
            else:
                cur.execute(
                    f"""
                    SELECT date_trunc('hour', created_at) AS hour, COUNT(*)
                    FROM {tbl}
                    WHERE created_at > now() - interval '1 day'
                    GROUP BY hour
                    ORDER BY hour
                    """
                )
                traces_per_hour = [
                    {
                        "hour": as_str(row[0].strftime("%H:%M")),
                        "count": as_int(row[1]),
                    }
                    for row in cur.fetchall()
                ]

            # Error rate (security flags with events)
            if sqlite:
                # Parse JSON in Python since SQLite has no jsonb_array_length
                cur.execute(f"SELECT security_flags FROM {tbl} WHERE security_flags IS NOT NULL")
                traces_with_security_events = 0
                for row in cur.fetchall():
                    try:
                        raw_flags = row[0]
                        if isinstance(raw_flags, str):
                            flags = as_json_dict(json.loads(raw_flags))
                        else:
                            flags = as_json_dict(raw_flags)
                        events = get_json_dict_list(flags, "events")
                        if events:
                            traces_with_security_events += 1
                    except (json.JSONDecodeError, TypeError):
                        pass
            else:
                cur.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM {tbl}
                    WHERE jsonb_array_length(
                        COALESCE(security_flags->'events', '[]'::jsonb)
                    ) > 0
                    """
                )
                traces_with_security_events = cur.fetchone()[0]

            # Total cost
            if sqlite:
                cur.execute(f"SELECT token_usage FROM {tbl}")
                total_cost = 0.0
                for row in cur.fetchall():
                    total_cost += float(_extract_json_int(row[0], "total_cost") or 0)
            else:
                cur.execute(
                    f"""
                    SELECT
                        COALESCE(SUM((token_usage->>'total_cost')::numeric), 0)
                    FROM {tbl}
                    """
                )
                total_cost = float(cur.fetchone()[0])

            # Cost in last 24h
            if sqlite:
                cur.execute(
                    f"SELECT token_usage FROM {tbl} WHERE created_at > datetime('now', '-1 day')"
                )
                cost_24h_total = 0.0
                for row in cur.fetchall():
                    cost_24h_total += float(_extract_json_int(row[0], "total_cost") or 0)
            else:
                cur.execute(
                    f"""
                    SELECT
                        COALESCE(SUM((token_usage->>'total_cost')::numeric), 0)
                    FROM {tbl}
                    WHERE created_at > now() - interval '1 day'
                    """
                )
                cost_24h_total = float(cur.fetchone()[0])

            summary: JsonDict = {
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
                "tool_usage": {as_str(k): as_int(v) for k, v in tool_usage.items()},
                "traces_per_hour": traces_per_hour,
                "security_event_count": as_int(traces_with_security_events),
                "total_cost": total_cost,
                "cost_24h_total": cost_24h_total,
            }
            return summary
    except Exception as e:
        logger.warning("Failed to get analytics summary: %s", e)
        return _empty_analytics()
