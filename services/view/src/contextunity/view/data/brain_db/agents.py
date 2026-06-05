"""Agent discovery layer."""

from contextunity.core import get_contextunit_logger
from contextunity.core.types import JsonDict

from .helpers import get_db_cursor, is_sqlite, table_name

logger = get_contextunit_logger(__name__)


def discover_agents_from_traces() -> list[JsonDict]:
    """Auto-discover unique agents from brain trace data."""
    try:
        with get_db_cursor() as cur:
            tbl = table_name("agent_traces")

            if is_sqlite():
                # SQLite has no MODE() WITHIN GROUP — use a subquery for primary_tenant
                avg_expr = "CAST(AVG(timing_ms) AS INTEGER)"
                cur.execute(
                    f"""
                    SELECT agent_id,
                           graph_name,
                           COUNT(*) AS request_count,
                           {avg_expr} AS avg_timing_ms,
                           MAX(created_at) AS last_activity,
                           COUNT(DISTINCT tenant_id) AS tenant_count,
                           COUNT(DISTINCT session_id) AS session_count,
                           tenant_id AS primary_tenant
                    FROM {tbl}
                    GROUP BY agent_id, graph_name
                    ORDER BY COUNT(*) DESC
                    """
                )
            else:
                cur.execute(
                    f"""
                    SELECT agent_id,
                           graph_name,
                           COUNT(*) AS request_count,
                           AVG(timing_ms)::int AS avg_timing_ms,
                           MAX(created_at) AS last_activity,
                           COUNT(DISTINCT tenant_id) AS tenant_count,
                           COUNT(DISTINCT session_id) AS session_count,
                           MODE() WITHIN GROUP (ORDER BY tenant_id) AS primary_tenant
                    FROM {tbl}
                    GROUP BY agent_id, graph_name
                    ORDER BY COUNT(*) DESC
                    """
                )
            agents: list[JsonDict] = []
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
    # Import inside the function to avoid circular dependencies
    from contextunity.view.models import Agent

    discovered = discover_agents_from_traces()
    synced = 0
    for agent_data in discovered:
        _, _created = Agent.objects.update_or_create(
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
