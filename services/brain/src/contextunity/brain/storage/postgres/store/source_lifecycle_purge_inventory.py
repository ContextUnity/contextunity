"""PostgreSQL source-purge inventory readers."""

from __future__ import annotations

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.source_purge_receipts import is_supported_engram_evidence_reference

from .engram_dependency_reconciliation import inventory_reconciled_engram_dependencies
from .helpers import PgConnection, fetch_all


async def inventory_engram_dependencies(
    conn: PgConnection, *, tenant_id: str, source_id: str, max_dependency_rows: int
) -> tuple[frozenset[str], int, bool]:
    """Return validated Engram dependencies or the tenant-wide fail-closed sentinel."""
    params = {
        "tenant_id": tenant_id,
        "source_id": source_id,
        "limit": max_dependency_rows + 1,
    }
    reference_rows = await fetch_all(
        conn,
        """SELECT reference_json FROM engram_evidence WHERE tenant_id = %(tenant_id)s
           ORDER BY engram_id, revision, ordinal LIMIT %(limit)s""",
        params,
    )
    if len(reference_rows) > max_dependency_rows:
        raise BrainValidationError(message="Source purge exceeds the configured dependency bound")
    if any(
        not is_supported_engram_evidence_reference(row.get("reference_json"))
        for row in reference_rows
    ):
        return frozenset(), 0, True
    remaining_capacity = max_dependency_rows - len(reference_rows)
    doomed_engrams, count = await inventory_reconciled_engram_dependencies(
        conn,
        tenant_id=tenant_id,
        source_id=source_id,
        max_dependency_rows=remaining_capacity,
    )
    return doomed_engrams, len(reference_rows) + count, False
