"""PostgreSQL authority for tenant-global Engram write identities."""

from __future__ import annotations

from contextunity.brain.core.exceptions import BrainValidationError

from .helpers import PgConnection, fetch_all_normalized


class EngramOperationLedgerMixin:
    """Own canonical operation replay and immutable archived-evidence checks."""

    async def _operation_replay(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        operation_id: str,
        operation_kind: str,
        request_digest: str,
    ) -> dict[str, object] | None:
        rows = await fetch_all_normalized(
            conn,
            """SELECT operation_kind, request_digest, engram_id::text AS engram_id, outcome_revision
               FROM engram_operations WHERE tenant_id = %(tenant_id)s
                 AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                 AND operation_id = %(operation_id)s FOR UPDATE""",
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "project_id": project_id,
                "operation_id": operation_id,
            },
        )
        if not rows:
            taken = await fetch_all_normalized(
                conn,
                """SELECT 1 FROM engram_operations WHERE tenant_id = %(tenant_id)s
                   AND operation_id = %(operation_id)s FOR UPDATE""",
                {"tenant_id": tenant_id, "operation_id": operation_id},
            )
            if taken:
                raise BrainValidationError("accepted Engram replay is unavailable")
            return None
        row = rows[0]
        if _required_text(row, "operation_kind") != operation_kind:
            raise BrainValidationError(
                "operation_id was already accepted for a different operation"
            )
        if _required_text(row, "request_digest") != request_digest:
            raise BrainValidationError("operation_id was already accepted with a different request")
        return row

    async def _record_operation(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        operation_id: str,
        operation_kind: str,
        request_digest: str,
        engram_id: str,
        outcome_revision: int,
    ) -> None:
        _ = await conn.execute(
            """INSERT INTO engram_operations (
                tenant_id, owner_user_id, project_id, operation_id, operation_kind,
                request_digest, engram_id, outcome_revision
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                tenant_id,
                user_id,
                project_id,
                operation_id,
                operation_kind,
                request_digest,
                engram_id,
                outcome_revision,
            ),
        )

    async def _archived_identity_exists(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        source_hash: str,
    ) -> bool:
        rows = await fetch_all_normalized(
            conn,
            """SELECT 1 FROM engrams AS engram JOIN engram_revisions AS revision
               ON revision.engram_id = engram.engram_id
              AND revision.revision = engram.current_revision
               WHERE engram.tenant_id = %(tenant_id)s AND engram.owner_user_id = %(user_id)s
                 AND engram.project_id = %(project_id)s AND engram.lifecycle = 'archived'
                 AND revision.source_hash = %(source_hash)s FOR SHARE OF engram""",
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "project_id": project_id,
                "source_hash": source_hash,
            },
        )
        return bool(rows)

    async def _active_content_hash_exists(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        content_hash: str,
    ) -> bool:
        rows = await fetch_all_normalized(
            conn,
            """SELECT 1 FROM engrams WHERE tenant_id = %(tenant_id)s
                 AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                 AND lifecycle = 'active' AND active_content_hash = %(content_hash)s
                 FOR UPDATE""",
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "project_id": project_id,
                "content_hash": content_hash,
            },
        )
        return bool(rows)


def _required_text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str):
        raise BrainValidationError("stored Engram operation is invalid")
    return value


__all__ = ("EngramOperationLedgerMixin",)
