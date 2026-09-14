"""SQLite claim leases for resumable consolidation dispatch and reconciliation."""

from __future__ import annotations

import time
from uuid import UUID, uuid4

from contextunity.brain.consolidation.models import StoredConsolidationRun

from .codecs import json_dumps
from .connection import SqliteConnectionMixin

_DISPATCH_CLAIM_SECONDS = 60.0
_CLAIM_CLOCK_MILLISECONDS = 1_000


def _claim_clock() -> int:
    """Return the SQLite lease clock with enough precision for bounded heartbeats."""
    return time.time_ns() // 1_000_000


def _claim_duration() -> int:
    """Return a positive lease duration in the durable SQLite clock unit."""
    return max(1, round(_DISPATCH_CLAIM_SECONDS * _CLAIM_CLOCK_MILLISECONDS))


class ConsolidationDispatchClaimsMixin(SqliteConnectionMixin):
    """Atomically acquire, renew, and fence private consolidation execution leases."""

    async def claim_consolidation_dispatch(self, record: StoredConsolidationRun) -> UUID | None:
        """Claim one pending run so concurrent starts cannot dispatch it twice."""
        return self._claim_consolidation_run(record, status="dispatch_pending")

    async def claim_consolidation_reconciliation(
        self, record: StoredConsolidationRun
    ) -> UUID | None:
        """Claim one running run so only one replay can reconcile its Worker result."""
        return self._claim_consolidation_run(record, status="running")

    def consolidation_claim_renewal_interval_seconds(self) -> float:
        """Renew before one third of the private claim can elapse."""
        return max(_DISPATCH_CLAIM_SECONDS / 3, 0.001)

    def _claim_consolidation_run(
        self, record: StoredConsolidationRun, *, status: str
    ) -> UUID | None:
        """Lease one exact immutable ledger row at its expected durable status."""
        claim_id = uuid4()
        now = _claim_clock()
        with self._get_connection() as db:
            cursor = db.execute(
                """
                UPDATE consolidation_runs
                SET dispatch_claim_id = ?, dispatch_claim_expires_at = ?
                WHERE run_id = ? AND tenant_id = ? AND owner_user_id = ? AND project_id = ?
                AND operation_id = ? AND request_digest = ? AND status = ?
                AND (dispatch_claim_id IS NULL OR dispatch_claim_expires_at <= ?)
                """,
                (
                    str(claim_id),
                    now + _claim_duration(),
                    str(record.run.run_id),
                    record.tenant_id,
                    record.user_id,
                    record.project_id,
                    str(record.request.operation_id),
                    record.run.request_digest,
                    status,
                    now,
                ),
            )
        return claim_id if cursor.rowcount == 1 else None

    async def renew_consolidation_claim(
        self, record: StoredConsolidationRun, *, claim_id: UUID
    ) -> bool:
        """Extend only the exact claim before it expires or another replay acquires it."""
        now = _claim_clock()
        with self._get_connection() as db:
            cursor = db.execute(
                """
                UPDATE consolidation_runs
                SET dispatch_claim_expires_at = ?
                WHERE run_id = ? AND tenant_id = ? AND owner_user_id = ? AND project_id = ?
                  AND operation_id = ? AND request_digest = ? AND dispatch_claim_id = ?
                  AND dispatch_claim_expires_at > ?
                """,
                (
                    now + _claim_duration(),
                    str(record.run.run_id),
                    record.tenant_id,
                    record.user_id,
                    record.project_id,
                    str(record.request.operation_id),
                    record.run.request_digest,
                    str(claim_id),
                    now,
                ),
            )
        return cursor.rowcount == 1

    async def update_claimed_consolidation_run(
        self, record: StoredConsolidationRun, *, claim_id: UUID, release_claim: bool = True
    ) -> bool:
        """Advance an active dispatch lease, optionally retaining its private fence."""
        with self._get_connection() as db:
            cursor = db.execute(
                """
                UPDATE consolidation_runs
                SET status = ?, run_json = ?,
                    dispatch_claim_id = CASE WHEN ? THEN NULL ELSE dispatch_claim_id END,
                    dispatch_claim_expires_at = CASE WHEN ? THEN NULL ELSE dispatch_claim_expires_at END
                WHERE run_id = ? AND tenant_id = ? AND owner_user_id = ? AND project_id = ?
                  AND operation_id = ? AND request_digest = ? AND dispatch_claim_id = ?
                  AND dispatch_claim_expires_at > ?
                """,
                (
                    record.run.status,
                    json_dumps(record.run.model_dump(mode="json")),
                    release_claim,
                    release_claim,
                    str(record.run.run_id),
                    record.tenant_id,
                    record.user_id,
                    record.project_id,
                    str(record.request.operation_id),
                    record.run.request_digest,
                    str(claim_id),
                    _claim_clock(),
                ),
            )
        return cursor.rowcount == 1


__all__ = ("ConsolidationDispatchClaimsMixin",)
