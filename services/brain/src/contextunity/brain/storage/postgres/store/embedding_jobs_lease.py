"""PostgreSQL leased embedding-job completion, retry, and terminal transitions."""

from __future__ import annotations

from abc import ABC

from contextunity.core.sdk.payload import get_int
from contextunity.core.types import JsonDict
from psycopg import AsyncConnection

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ...embedding_jobs import (
    EmbeddingJobStatus,
    EmbeddingTransitionStatus,
    embedding_metadata,
    embedding_transition_result,
    first_row,
)
from .base import PostgresStoreBase
from .helpers import Json, execute, fetch_all, vec


class EmbeddingJobsLeaseMixin(PostgresStoreBase, ABC):
    """Lease-gated embedding completion and failure transitions."""

    async def complete_embedding_job(
        self,
        *,
        tenant_id: str,
        job_id: str,
        lease_id: str,
        vector: list[float],
    ) -> JsonDict:
        """Persist vector and status in one transaction for a valid lease."""
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                "SELECT cell_id, content_hash, profile, attempt, status FROM cell_embedding_jobs "
                "WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s AND lease_id = %(lease_id)s "
                "FOR UPDATE",
                {"tenant_id": tenant_id, "job_id": job_id, "lease_id": lease_id},
            )
            row = first_row(rows)
            if row is None or row["status"] != "processing":
                return {"status": "rejected", "reason_code": "stale_lease"}
            cell = await fetch_all(
                conn,
                "SELECT content_hash FROM cells WHERE tenant_id = %(tenant_id)s "
                "AND id = %(cell_id)s AND " + CELL_CURRENTNESS_SQL,
                {"tenant_id": tenant_id, "cell_id": row["cell_id"]},
            )
            cell_row = first_row(cell)
            if cell_row is None or cell_row["content_hash"] != row["content_hash"]:
                await execute(
                    conn,
                    "UPDATE cell_embedding_jobs SET status = 'skipped', "
                    "error_code = 'content_superseded', lease_id = NULL, lease_until = NULL, "
                    "updated_at = now() WHERE job_id = %(job_id)s",
                    {"job_id": job_id},
                )
                return {"status": "skipped", "reason_code": "content_superseded"}
            updated = await fetch_all(
                conn,
                "UPDATE cells SET embedding = %(embedding)s::vector, updated_at = now() "
                "WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s "
                "AND content_hash = %(content_hash)s AND " + CELL_CURRENTNESS_SQL + " RETURNING id",
                {
                    "embedding": vec(vector),
                    "tenant_id": tenant_id,
                    "cell_id": row["cell_id"],
                    "content_hash": row["content_hash"],
                },
            )
            if not updated:
                await execute(
                    conn,
                    "UPDATE cell_embedding_jobs SET status = 'skipped', "
                    "error_code = 'content_superseded', lease_id = NULL, lease_until = NULL, "
                    "updated_at = now() WHERE job_id = %(job_id)s",
                    {"job_id": job_id},
                )
                return {"status": "skipped", "reason_code": "content_superseded"}
            await self._update_cell_meta(
                conn,
                tenant_id=tenant_id,
                cell_id=str(row["cell_id"]),
                status="ready",
                profile=str(row["profile"]),
                content_hash=str(row["content_hash"]),
                attempt=get_int(row, "attempt"),
            )
            await execute(
                conn,
                "UPDATE cell_embedding_jobs SET status = 'ready', lease_id = NULL, lease_until = NULL, "
                "updated_at = now() WHERE job_id = %(job_id)s",
                {"job_id": job_id},
            )
            return {"status": "ready", "attempt": row["attempt"]}

    async def restore_cell_embedding(
        self,
        *,
        tenant_id: str,
        cell_id: str,
        vector: list[float],
    ) -> None:
        """Restore one archived vector without inventing an enrichment job."""
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                "UPDATE cells SET embedding = %(embedding)s::vector, updated_at = now() "
                "WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s RETURNING id",
                {
                    "embedding": vec(vector),
                    "tenant_id": tenant_id,
                    "cell_id": cell_id,
                },
            )
            if not rows:
                raise BrainValidationError("Cannot restore a vector for a missing BrainCell")

    async def fail_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> JsonDict:
        """Release a leased job for deterministic retry."""
        return await self._set_failure(
            tenant_id=tenant_id,
            job_id=job_id,
            lease_id=lease_id,
            error_code=error_code,
            status="pending",
        )

    async def get_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str
    ) -> JsonDict | None:
        """Return reference metadata for one valid processing lease."""
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                "SELECT job_id, cell_id, content_hash, profile, attempt, status FROM cell_embedding_jobs "
                "WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s AND lease_id = %(lease_id)s",
                {"tenant_id": tenant_id, "job_id": job_id, "lease_id": lease_id},
            )
            return first_row(rows)

    async def mark_embedding_skipped(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> JsonDict:
        """Mark a deterministic no-work status without writing a vector."""
        return await self._set_failure(
            tenant_id=tenant_id,
            job_id=job_id,
            lease_id=lease_id,
            error_code=error_code,
            status="skipped",
        )

    async def terminal_fail_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> JsonDict:
        """Mark a leased job terminally failed."""
        return await self._set_failure(
            tenant_id=tenant_id,
            job_id=job_id,
            lease_id=lease_id,
            error_code=error_code,
            status="failed",
        )

    async def _set_failure(
        self,
        *,
        tenant_id: str,
        job_id: str,
        lease_id: str,
        error_code: str,
        status: EmbeddingTransitionStatus,
    ) -> JsonDict:
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                "SELECT cell_id, content_hash, profile, attempt, status FROM cell_embedding_jobs "
                "WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s FOR UPDATE",
                {"tenant_id": tenant_id, "job_id": job_id},
            )
            row = first_row(rows)
            if status == "failed" and row is not None and row["status"] == "failed":
                return embedding_transition_result(
                    status="failed",
                    attempt=get_int(row, "attempt"),
                    error_code=error_code,
                    idempotent=True,
                )
            lease = await fetch_all(
                conn,
                "SELECT 1 FROM cell_embedding_jobs WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s "
                "AND lease_id = %(lease_id)s",
                {"tenant_id": tenant_id, "job_id": job_id, "lease_id": lease_id},
            )
            if row is None or row["status"] != "processing" or not lease:
                return {"status": "rejected", "reason_code": "stale_lease"}
            updated = await self._update_cell_meta(
                conn,
                tenant_id=tenant_id,
                cell_id=str(row["cell_id"]),
                status=status,
                profile=str(row["profile"]),
                content_hash=str(row["content_hash"]),
                attempt=get_int(row, "attempt"),
                error_code=error_code,
            )
            if not updated:
                await execute(
                    conn,
                    "UPDATE cell_embedding_jobs SET status = 'skipped', "
                    "error_code = 'content_superseded', lease_id = NULL, lease_until = NULL, "
                    "updated_at = now() WHERE job_id = %(job_id)s",
                    {"job_id": job_id},
                )
                return {"status": "skipped", "reason_code": "content_superseded"}
            await execute(
                conn,
                "UPDATE cell_embedding_jobs SET status = %(status)s, error_code = %(error_code)s, "
                "lease_id = NULL, lease_until = NULL, updated_at = now() WHERE job_id = %(job_id)s",
                {"status": status, "error_code": error_code, "job_id": job_id},
            )
            return embedding_transition_result(
                status=status,
                attempt=get_int(row, "attempt"),
                error_code=error_code,
            )

    async def _update_cell_meta(
        self,
        conn: AsyncConnection[object],
        *,
        tenant_id: str,
        cell_id: str,
        status: EmbeddingJobStatus,
        profile: str,
        content_hash: str,
        attempt: int,
        error_code: str | None = None,
    ) -> bool:
        patch = embedding_metadata(
            profile=profile,
            content_hash=content_hash,
            attempt=attempt,
            status=status,
            error_code=error_code,
        )
        updated = await fetch_all(
            conn,
            "UPDATE cells SET struct_data = (struct_data - 'embedding_error_code') "
            "|| %(patch)s::jsonb, updated_at = now() "
            "WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s "
            "AND content_hash = %(content_hash)s "
            "AND source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL "
            "AND " + CELL_CURRENTNESS_SQL + " RETURNING id",
            {
                "patch": Json(patch),
                "tenant_id": tenant_id,
                "cell_id": cell_id,
                "content_hash": content_hash,
            },
        )
        return bool(updated)


__all__ = ["EmbeddingJobsLeaseMixin"]
