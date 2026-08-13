"""PostgreSQL source currentness query."""

from __future__ import annotations

from collections.abc import Sequence

from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from .base import PostgresStoreBase
from .helpers import fetch_all


class SourceLifecycleCurrentnessMixin(PostgresStoreBase):
    async def current_cell_ids(self, *, tenant_id: str, cell_ids: Sequence[str]) -> frozenset[str]:
        if not cell_ids:
            return frozenset()
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                f"""
                SELECT cells.id FROM cells
                WHERE cells.tenant_id = %(tenant_id)s
                  AND cells.id = ANY(%(cell_ids)s::text[])
                  AND {CELL_CURRENTNESS_SQL}
                """,
                {"tenant_id": tenant_id, "cell_ids": list(cell_ids)},
            )
            return frozenset(str(row.get("id")) for row in rows)
