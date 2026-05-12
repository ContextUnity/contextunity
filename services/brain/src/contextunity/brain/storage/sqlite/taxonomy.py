"""Taxonomy storage (SQLite implementation).

Contract-compatible with ``postgres/store/taxonomy.py``.
"""

from __future__ import annotations

from typing import Any

from .codecs import json_dumps, json_loads
from .connection import SqliteConnectionMixin


class TaxonomyMixin(SqliteConnectionMixin):
    """SQLite taxonomy operations matching Postgres contract."""

    async def upsert_taxonomy(
        self,
        *,
        tenant_id: str,
        domain: str,
        name: str,
        path: str,
        keywords: list[str],
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Upsert a taxonomy node."""
        with self._get_connection() as db:
            db.execute(
                """
                INSERT INTO catalog_taxonomy
                    (tenant_id, domain, name, path, keywords, metadata, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT (tenant_id, domain, path) DO UPDATE SET
                    name = excluded.name,
                    keywords = excluded.keywords,
                    metadata = excluded.metadata,
                    updated_at = datetime('now')
                """,
                (
                    tenant_id,
                    domain,
                    name,
                    path,
                    json_dumps(keywords),
                    json_dumps(metadata or {}),
                ),
            )
            db.commit()

    async def get_all_taxonomy(
        self, *, tenant_id: str, domain: str | None = None
    ) -> list[dict[str, Any]]:
        """Get all taxonomy nodes, optionally filtered by domain."""
        query = "SELECT * FROM catalog_taxonomy WHERE tenant_id = ?"
        params: list[Any] = [tenant_id]

        if domain:
            query += " AND domain = ?"
            params.append(domain)

        with self._get_connection() as db:
            cursor = db.execute(query, params)
            rows = cursor.fetchall()

        results = []
        for r in rows:
            d = dict(r)
            d["keywords"] = json_loads(d.get("keywords"))
            d["metadata"] = json_loads(d.get("metadata"))
            results.append(d)
        return results


__all__ = ["TaxonomyMixin"]
