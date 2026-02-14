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
    }
)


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


def get_traces(
    limit: int = 100,
    tenant_id: str | None = None,
    agent_id: str | None = None,
) -> list[dict[str, Any]]:
    """Read agent traces from brain.agent_traces with optional filtering."""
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

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            params.append(limit)

            cur.execute(
                f"""
                SELECT id, tenant_id, agent_id, session_id, user_id,
                       graph_name, tool_calls, token_usage, timing_ms,
                       security_flags, metadata, created_at
                FROM brain.agent_traces
                {where}
                ORDER BY created_at DESC
                LIMIT %s
                """,
                params,
            )
            columns = [col.name for col in cur.description]
            rows = cur.fetchall()
            results = []
            for row in rows:
                d = dict(zip(columns, row))
                d["id"] = str(d["id"])
                if d.get("created_at"):
                    d["created_at"] = d["created_at"].isoformat()
                _parse_jsonb(d)
                results.append(d)
            return results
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
                       security_flags, metadata, created_at
                FROM brain.agent_traces
                WHERE id::text = %s
                """,
                [trace_id],
            )
            columns = [col.name for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            d = dict(zip(columns, row))
            d["id"] = str(d["id"])
            if d.get("created_at"):
                d["created_at"] = d["created_at"].isoformat()
            _parse_jsonb(d)
            return d
    except Exception as e:
        logger.warning("Failed to read trace %s: %s", trace_id, e)
        return None


def get_episodic_events(limit: int = 100) -> list[dict[str, Any]]:
    """Read episodic events from brain.episodic_events."""
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, tenant_id, user_id, session_id,
                       content, metadata, created_at
                FROM brain.episodic_events
                ORDER BY created_at DESC
                LIMIT %s
                """,
                [limit],
            )
            columns = [col.name for col in cur.description]
            rows = cur.fetchall()
            results = []
            for row in rows:
                d = dict(zip(columns, row))
                d["id"] = str(d["id"])
                if d.get("created_at"):
                    d["created_at"] = d["created_at"].isoformat()
                _parse_jsonb(d)
                results.append(d)
            return results
    except Exception as e:
        logger.warning("Failed to read brain.episodic_events: %s", e)
        return []


def get_knowledge_stats() -> dict[str, Any]:
    """Get knowledge node statistics from brain.knowledge_nodes."""
    try:
        with connection.cursor() as cur:
            # Total count
            cur.execute("SELECT COUNT(*) FROM brain.knowledge_nodes")
            total = cur.fetchone()[0]

            # By node_kind
            cur.execute(
                """
                SELECT COALESCE(node_kind, 'unknown'), COUNT(*)
                FROM brain.knowledge_nodes
                GROUP BY node_kind
                ORDER BY COUNT(*) DESC
                """
            )
            by_kind = {row[0]: row[1] for row in cur.fetchall()}

            # By source_type
            cur.execute(
                """
                SELECT COALESCE(source_type, 'unknown'), COUNT(*)
                FROM brain.knowledge_nodes
                GROUP BY source_type
                ORDER BY COUNT(*) DESC
                """
            )
            by_source = {row[0]: row[1] for row in cur.fetchall()}

            return {
                "total": total,
                "by_kind": by_kind,
                "by_source": by_source,
            }
    except Exception as e:
        logger.warning("Failed to read brain.knowledge_nodes: %s", e)
        return {"total": 0, "by_kind": {}, "by_source": {}}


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

            return {
                "total": total,
                "by_agent": by_agent,
                "by_graph": by_graph,
            }
    except Exception as e:
        logger.warning("Failed to get trace stats: %s", e)
        return {"total": 0, "by_agent": {}, "by_graph": {}}


def get_episode_stats() -> dict[str, Any]:
    """Get episodic event statistics."""
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM brain.episodic_events")
            total = cur.fetchone()[0]

            cur.execute("SELECT MIN(created_at), MAX(created_at) FROM brain.episodic_events")
            row = cur.fetchone()
            oldest = row[0].isoformat() if row[0] else None
            newest = row[1].isoformat() if row[1] else None

            return {"total": total, "oldest": oldest, "newest": newest}
    except Exception as e:
        logger.warning("Failed to get episode stats: %s", e)
        return {"total": 0, "oldest": None, "newest": None}


def discover_agents_from_traces() -> list[dict[str, Any]]:
    """Auto-discover unique agents from brain trace data.

    Returns agent records derived from actual trace data.
    """
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT agent_id,
                       graph_name,
                       COUNT(*) AS request_count,
                       MAX(created_at) AS last_activity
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
                last_active = row[3]

                # Derive service from agent_id prefix
                service = agent_id.split(":")[0] if ":" in agent_id else "unknown"

                agents.append(
                    {
                        "agent_id": agent_id,
                        "agent_name": agent_id.split(":")[-1].replace("_", " ").title()
                        if ":" in agent_id
                        else agent_id,
                        "service": service,
                        "agent_type": graph or "dispatcher",
                        "status": "active",
                        "request_count": count,
                        "last_activity": last_active,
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
    from src.contextunity.models import Agent

    discovered = discover_agents_from_traces()
    synced = 0
    for agent_data in discovered:
        _, created = Agent.objects.update_or_create(
            agent_id=agent_data["agent_id"],
            defaults={
                "agent_name": agent_data["agent_name"],
                "service": agent_data["service"],
                "agent_type": agent_data["agent_type"],
                "status": agent_data["status"],
                "request_count": agent_data["request_count"],
                "last_activity": agent_data["last_activity"],
            },
        )
        synced += 1
    return synced
