"""Analytics and dashboard summary layer."""

from contextunity.core import get_contextunit_logger

from .helpers import get_db_cursor
from .schemas import DbAnalyticsDict

logger = get_contextunit_logger(__name__)


def get_analytics_summary() -> DbAnalyticsDict:
    """Get rich analytics summary for the dashboard index."""
    try:
        with get_db_cursor() as cur:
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
                    COALESCE(SUM((token_usage->>'input_tokens')::numeric::int), 0),
                    COALESCE(SUM((token_usage->>'output_tokens')::numeric::int), 0)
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
                    COALESCE(SUM((token_usage->>'input_tokens')::numeric::int), 0),
                    COALESCE(SUM((token_usage->>'output_tokens')::numeric::int), 0)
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

            # Total cost
            cur.execute(
                """
                SELECT
                    COALESCE(SUM((token_usage->>'total_cost')::numeric), 0)
                FROM brain.agent_traces
                """
            )
            total_cost = float(cur.fetchone()[0])

            # Cost in last 24h
            cur.execute(
                """
                SELECT
                    COALESCE(SUM((token_usage->>'total_cost')::numeric), 0)
                FROM brain.agent_traces
                WHERE created_at > now() - interval '1 day'
                """
            )
            cost_24h_total = float(cur.fetchone()[0])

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
                "total_cost": total_cost,
                "cost_24h_total": cost_24h_total,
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
            "total_cost": 0.0,
            "cost_24h_total": 0.0,
        }
