"""Blackboard storage — Flat Memory (SQLite implementation).

Contract-compatible with ``postgres/store/blackboard.py``:
- ``write_blackboard`` returns ``{id, scope_path, created_at}``
- ``read_blackboard`` accepts ``ids`` list, returns record dicts
- ``prune_expired_blackboard`` deletes records past ``ttl_until``
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from contextunity.core import get_contextunit_logger

from .codecs import json_dumps, json_loads
from .connection import SqliteConnectionMixin

logger = get_contextunit_logger(__name__)


class BlackboardMixin(SqliteConnectionMixin):
    """SQLite blackboard operations matching Postgres contract."""

    async def write_blackboard(
        self,
        *,
        tenant_id: str,
        scope_path: str,
        content: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        """Write a blackboard record, return its UUID."""
        record_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        ttl_until = None
        if ttl_seconds and ttl_seconds > 0:
            ttl_until = (now + timedelta(seconds=ttl_seconds)).isoformat()

        with self._get_connection() as db:
            db.execute(
                """
                INSERT INTO blackboard_records
                    (id, tenant_id, scope_path, content, metadata,
                     ttl_until, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    tenant_id,
                    scope_path,
                    json_dumps(content),
                    json_dumps(metadata or {}),
                    ttl_until,
                    created_by,
                    now.isoformat(),
                ),
            )
            db.commit()

        logger.debug(
            "Blackboard write: id=%s scope=%s tenant=%s ttl=%s",
            record_id,
            scope_path,
            tenant_id,
            ttl_seconds,
        )

        return {
            "id": record_id,
            "scope_path": scope_path,
            "created_at": now.isoformat(),
        }

    async def read_blackboard(
        self,
        *,
        ids: list[str],
        tenant_id: str,
    ) -> list[dict[str, Any]]:
        """Read blackboard records by UUIDs, excluding expired TTL."""
        if not ids:
            return []

        placeholders = ", ".join("?" for _ in ids)
        now = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as db:
            cursor = db.execute(
                f"""
                SELECT id, content, metadata, scope_path, created_at, created_by
                FROM blackboard_records
                WHERE id IN ({placeholders})
                  AND tenant_id = ?
                  AND (ttl_until IS NULL OR ttl_until > ?)
                ORDER BY created_at
                """,
                (*ids, tenant_id, now),
            )
            rows = cursor.fetchall()

        records = []
        for row in rows:
            records.append(
                {
                    "id": row["id"],
                    "content": json_loads(row["content"]),
                    "metadata": json_loads(row["metadata"]),
                    "scope_path": row["scope_path"],
                    "created_at": row["created_at"],
                    "created_by": row["created_by"],
                }
            )

        logger.debug(
            "Blackboard read: requested=%d found=%d tenant=%s",
            len(ids),
            len(records),
            tenant_id,
        )
        return records

    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int:
        """Delete blackboard records whose TTL has expired."""
        now = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as db:
            if tenant_id:
                cursor = db.execute(
                    "DELETE FROM blackboard_records WHERE ttl_until < ? AND tenant_id = ?",
                    (now, tenant_id),
                )
            else:
                cursor = db.execute(
                    "DELETE FROM blackboard_records WHERE ttl_until < ? AND ttl_until IS NOT NULL",
                    (now,),
                )
            db.commit()
            deleted = cursor.rowcount or 0

        if deleted > 0:
            logger.info("Blackboard prune: deleted=%d tenant=%s", deleted, tenant_id or "all")
        return deleted


__all__ = ["BlackboardMixin"]
