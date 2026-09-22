"""PostgreSQL dispatch leases for the Brain-owned consolidation ledger."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from contextunity.brain.consolidation.models import StoredConsolidationRun

from .base import PostgresStoreBase

_DISPATCH_CLAIM_TTL = timedelta(seconds=60)


class ConsolidationDispatchClaimsMixin(PostgresStoreBase):
    """Atomically fence outbound dispatch without exposing a public run state."""

    async def claim_consolidation_dispatch(self, record: StoredConsolidationRun) -> UUID | None:
        """Lease one pending run, allowing a retry after a crashed lease expires."""
        return await self._claim_consolidation_run(record, status="dispatch_pending")

    async def claim_consolidation_reconciliation(
        self, record: StoredConsolidationRun
    ) -> UUID | None:
        """Lease one running run so concurrent replays cannot curate it twice."""
        return await self._claim_consolidation_run(record, status="running")

    def consolidation_claim_renewal_interval_seconds(self) -> float:
        """Renew before one third of the private claim can elapse."""
        return _DISPATCH_CLAIM_TTL.total_seconds() / 3

    async def _claim_consolidation_run(
        self, record: StoredConsolidationRun, *, status: str
    ) -> UUID | None:
        """Atomically lease one immutable ledger row in its expected durable state."""
        claim_id = uuid4()
        now = datetime.now(UTC)
        async with await self.tenant_connection(record.tenant_id, record.user_id) as conn:
            cursor = await conn.execute(
                """
                UPDATE consolidation_runs
                SET dispatch_claim_id = %(claim_id)s,
                    dispatch_claim_expires_at = %(expires_at)s
                WHERE run_id = %(run_id)s AND tenant_id = %(tenant_id)s
                  AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                  AND operation_id = %(operation_id)s AND request_digest = %(request_digest)s
        AND status = %(status)s
                  AND (dispatch_claim_id IS NULL OR dispatch_claim_expires_at <= %(now)s)
                """,
                {
                    "claim_id": str(claim_id),
                    "expires_at": now + _DISPATCH_CLAIM_TTL,
                    "now": now,
                    "run_id": str(record.run.run_id),
                    "tenant_id": record.tenant_id,
                    "user_id": record.user_id,
                    "project_id": record.project_id,
                    "operation_id": str(record.request.operation_id),
                    "request_digest": record.run.request_digest,
                    "status": status,
                },
            )
        return claim_id if cursor.rowcount == 1 else None

    async def renew_consolidation_claim(
        self, record: StoredConsolidationRun, *, claim_id: UUID
    ) -> bool:
        """Extend only the exact still-live lease held by this Brain replay."""
        now = datetime.now(UTC)
        async with await self.tenant_connection(record.tenant_id, record.user_id) as conn:
            cursor = await conn.execute(
                """
                UPDATE consolidation_runs
                SET dispatch_claim_expires_at = %(expires_at)s
                WHERE run_id = %(run_id)s AND tenant_id = %(tenant_id)s
                  AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                  AND operation_id = %(operation_id)s AND request_digest = %(request_digest)s
                  AND dispatch_claim_id = %(claim_id)s
                  AND dispatch_claim_expires_at > %(now)s
                """,
                {
                    "expires_at": now + _DISPATCH_CLAIM_TTL,
                    "now": now,
                    "claim_id": str(claim_id),
                    "run_id": str(record.run.run_id),
                    "tenant_id": record.tenant_id,
                    "user_id": record.user_id,
                    "project_id": record.project_id,
                    "operation_id": str(record.request.operation_id),
                    "request_digest": record.run.request_digest,
                },
            )
        return cursor.rowcount == 1

    async def update_claimed_consolidation_run(
        self, record: StoredConsolidationRun, *, claim_id: UUID, release_claim: bool = True
    ) -> bool:
        """Advance only the active lease holder, optionally retaining its private fence."""
        now = datetime.now(UTC)
        async with await self.tenant_connection(record.tenant_id, record.user_id) as conn:
            cursor = await conn.execute(
                """
                UPDATE consolidation_runs
                SET status = %(status)s, run_json = %(run_json)s,
                    dispatch_claim_id = CASE WHEN %(release_claim)s THEN NULL ELSE dispatch_claim_id END,
                    dispatch_claim_expires_at = CASE
                        WHEN %(release_claim)s THEN NULL ELSE dispatch_claim_expires_at END
                WHERE run_id = %(run_id)s AND tenant_id = %(tenant_id)s
                  AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                  AND operation_id = %(operation_id)s AND request_digest = %(request_digest)s
                  AND dispatch_claim_id = %(claim_id)s
                  AND dispatch_claim_expires_at > %(now)s
                """,
                {
                    "status": record.run.status,
                    "run_json": Jsonb(record.run.model_dump(mode="json")),
                    "release_claim": release_claim,
                    "now": now,
                    "claim_id": str(claim_id),
                    "run_id": str(record.run.run_id),
                    "tenant_id": record.tenant_id,
                    "user_id": record.user_id,
                    "project_id": record.project_id,
                    "operation_id": str(record.request.operation_id),
                    "request_digest": record.run.request_digest,
                },
            )
        return cursor.rowcount == 1


__all__ = ("ConsolidationDispatchClaimsMixin",)
