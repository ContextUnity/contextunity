"""Agent traces storage (SQLite implementation).

Contract-compatible with ``postgres/store/traces.py``.
"""

from __future__ import annotations

import uuid
from typing import Any

from contextunity.core import get_contextunit_logger

from .codecs import json_dumps, json_loads
from .connection import SqliteConnectionMixin

logger = get_contextunit_logger(__name__)


class TracesMixin(SqliteConnectionMixin):
    """SQLite trace operations matching Postgres contract."""

    async def log_trace(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        session_id: str | None = None,
        user_id: str | None = None,
        graph_name: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        token_usage: dict[str, Any] | None = None,
        timing_ms: int | None = None,
        security_flags: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        provenance: list[str] | None = None,
    ) -> str:
        """Log an agent execution trace. Returns generated trace UUID."""
        trace_id = str(uuid.uuid4())

        with self._get_connection() as db:
            db.execute(
                """
                INSERT INTO agent_traces
                    (id, tenant_id, agent_id, session_id, user_id, graph_name,
                     tool_calls, token_usage, timing_ms, security_flags,
                     metadata, provenance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trace_id,
                    tenant_id,
                    agent_id,
                    session_id,
                    user_id,
                    graph_name,
                    json_dumps(tool_calls or []),
                    json_dumps(token_usage or {}),
                    timing_ms,
                    json_dumps(security_flags or {}),
                    json_dumps(metadata or {}),
                    json_dumps(provenance),
                ),
            )
            db.commit()

        return trace_id

    async def get_traces(
        self,
        *,
        tenant_id: str,
        user_id: str | None = None,
        agent_id: str | None = None,
        session_id: str | None = None,
        limit: int = 20,
        since: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get agent traces with optional filters."""
        conditions = ["tenant_id = ?"]
        params: list[Any] = [tenant_id]

        if user_id:
            conditions.append("user_id = ?")
            params.append(user_id)
        if agent_id:
            conditions.append("agent_id = ?")
            params.append(agent_id)
        if session_id:
            conditions.append("session_id = ?")
            params.append(session_id)
        if since:
            conditions.append("created_at > ?")
            params.append(since)

        where = " AND ".join(conditions)
        params.append(limit)

        with self._get_connection() as db:
            cursor = db.execute(
                f"""
                SELECT id, tenant_id, agent_id, session_id, user_id,
                       graph_name, tool_calls, token_usage, timing_ms,
                       security_flags, metadata, provenance, created_at
                FROM agent_traces
                WHERE {where}
                ORDER BY created_at DESC
                LIMIT ?
                """,
                params,
            )
            rows = cursor.fetchall()

        results = []
        for r in rows:
            d = dict(r)
            for key in ("tool_calls", "token_usage", "security_flags", "metadata"):
                d[key] = json_loads(d.get(key))
            if d.get("provenance") and isinstance(d["provenance"], str):
                d["provenance"] = json_loads(d["provenance"])
            results.append(d)

        return results


__all__ = ["TracesMixin"]
