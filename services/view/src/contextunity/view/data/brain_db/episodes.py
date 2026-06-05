"""Episodic events layer."""

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonDict

from .helpers import (
    format_row,
    get_db_cursor,
    is_sqlite,
    limit_clause,
    param_placeholder,
    table_name,
)
from .schemas import EpisodeRow, EpisodeStats

logger = get_contextunit_logger(__name__)


def _to_episode_row(d: JsonDict) -> EpisodeRow:
    """Build an ``EpisodeRow`` from a raw DB dict.

    Extracts only the fields declared in the TypedDict, falling back to
    sensible defaults for missing optional columns.
    """
    row: EpisodeRow = {
        "id": str(d.get("id", "")),
        "tenant_id": str(d.get("tenant_id", "")),
        "session_id": str(d.get("session_id", "")),
        "context_type": str(d.get("context_type", "")),
        "content": str(d.get("content", "")),
        "created_at": str(d.get("created_at", "")),
    }
    if "user_id" in d:
        row["user_id"] = str(d["user_id"])
    if "metadata" in d:
        row["metadata"] = as_json_dict(d["metadata"])
    if "error" in d:
        row["error"] = str(d["error"])
    if "auth_subject" in d:
        row["auth_subject"] = str(d["auth_subject"])
    if "client_ip" in d:
        row["client_ip"] = str(d["client_ip"])
    return row


def get_episodic_events(
    limit: int = 100,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> list[EpisodeRow]:
    """Read episodic events from brain.episodic_events."""
    try:
        with get_db_cursor() as cur:
            p = param_placeholder()
            tbl = table_name("episodic_events")
            conditions: list[str] = []
            params: list[str | int] = []
            if tenant_id:
                conditions.append(f"tenant_id = {p}")
                params.append(tenant_id)
            if user_id:
                conditions.append(f"user_id = {p}")
                params.append(user_id)
            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            lim = limit_clause(limit, params)

            query = [
                "SELECT id, tenant_id, user_id, session_id,",
                "       content, metadata, created_at",
                f"FROM {tbl}",
                where,
                "ORDER BY created_at DESC",
                lim,
            ]
            cur.execute("\n".join(query), params)
            columns = [col[0] for col in cur.description]
            return [_to_episode_row(format_row(row, columns)) for row in cur.fetchall()]
    except Exception as e:
        logger.warning("Failed to read brain.episodic_events: %s", e)
        return []


def get_episode_by_id(episode_id: str) -> EpisodeRow | None:
    """Read a single episodic event by ID with full content."""
    try:
        with get_db_cursor() as cur:
            p = param_placeholder()
            tbl = table_name("episodic_events")
            if is_sqlite():
                id_filter = f"CAST(id AS TEXT) = {p}"
            else:
                id_filter = f"id::text = {p}"

            cur.execute(
                f"""
                SELECT id, tenant_id, user_id, session_id,
                       content, metadata, created_at
                FROM {tbl}
                WHERE {id_filter}
                """,
                [episode_id],
            )
            columns = [col[0] for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            return _to_episode_row(format_row(row, columns))
    except Exception as e:
        logger.warning("Failed to read episode %s: %s", episode_id, e)
        return None


def get_episode_stats(tenant_id: str | None = None) -> EpisodeStats:
    """Get episodic event statistics."""
    try:
        with get_db_cursor() as cur:
            p = param_placeholder()
            tbl = table_name("episodic_events")
            where = f"WHERE tenant_id = {p}" if tenant_id else ""
            params = [tenant_id] if tenant_id else []

            query = [f"SELECT COUNT(*) FROM {tbl}", where]
            cur.execute("\n".join(query), params)
            total = cur.fetchone()[0]

            query_bounds = [
                f"SELECT MIN(created_at), MAX(created_at) FROM {tbl}",
                where,
            ]
            cur.execute("\n".join(query_bounds), params)
            row = cur.fetchone()
            oldest_raw, newest_raw = row
            oldest = (
                oldest_raw.isoformat()
                if oldest_raw and hasattr(oldest_raw, "isoformat")
                else str(oldest_raw)
                if oldest_raw
                else None
            )
            newest = (
                newest_raw.isoformat()
                if newest_raw and hasattr(newest_raw, "isoformat")
                else str(newest_raw)
                if newest_raw
                else None
            )

            return {
                "total_episodes": int(total),
                "oldest": oldest,
                "newest": newest,
            }
    except Exception as e:
        logger.warning("Failed to get episode stats: %s", e)
        return {"total_episodes": 0, "oldest": None, "newest": None}
