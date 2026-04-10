"""Episodic events layer."""

from typing import Any

from contextunity.core import get_context_unit_logger

from .helpers import _format_row, get_db_cursor
from .schemas import EpisodeRow, EpisodeStats

logger = get_context_unit_logger(__name__)


def get_episodic_events(
    limit: int = 100,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> list[EpisodeRow]:
    """Read episodic events from brain.episodic_events."""
    try:
        with get_db_cursor() as cur:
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


def get_episode_by_id(episode_id: str) -> EpisodeRow | None:
    """Read a single episodic event by ID with full content."""
    try:
        with get_db_cursor() as cur:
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


def get_episode_stats(tenant_id: str | None = None) -> EpisodeStats:
    """Get episodic event statistics."""
    try:
        with get_db_cursor() as cur:
            where = "WHERE tenant_id = %s" if tenant_id else ""
            params = [tenant_id] if tenant_id else []

            query = ["SELECT COUNT(*) FROM brain.episodic_events", where]
            cur.execute("\n".join(query), params)
            total = cur.fetchone()[0]

            query_bounds = [
                "SELECT MIN(created_at), MAX(created_at) FROM brain.episodic_events",
                where,
            ]
            cur.execute("\n".join(query_bounds), params)
            row = cur.fetchone()
            oldest = row[0].isoformat() if row[0] else None
            newest = row[1].isoformat() if row[1] else None

            return {"total": total, "oldest": oldest, "newest": newest}
    except Exception as e:
        logger.warning("Failed to get episode stats: %s", e)
        return {"total": 0, "oldest": None, "newest": None}
