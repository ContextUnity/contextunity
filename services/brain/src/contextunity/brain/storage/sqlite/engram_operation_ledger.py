"""SQLite authority for tenant-global Engram write identities."""

from __future__ import annotations

import sqlite3

from contextunity.brain.core.exceptions import BrainValidationError


class EngramOperationLedgerMixin:
    """Own canonical operation replay and immutable archived-evidence checks."""

    @staticmethod
    def _operation_replay(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        operation_id: str,
        operation_kind: str,
        request_digest: str,
    ) -> sqlite3.Row | None:
        row = db.execute(
            """SELECT operation_kind, request_digest, engram_id, outcome_revision
               FROM engram_operations WHERE tenant_id = ? AND owner_user_id = ?
                 AND project_id = ? AND operation_id = ?""",
            (tenant_id, user_id, project_id, operation_id),
        ).fetchone()
        if row is None:
            taken = db.execute(
                "SELECT 1 FROM engram_operations WHERE tenant_id = ? AND operation_id = ?",
                (tenant_id, operation_id),
            ).fetchone()
            if taken is not None:
                raise BrainValidationError("accepted Engram replay is unavailable")
            return None
        if row["operation_kind"] != operation_kind:
            raise BrainValidationError(
                "operation_id was already accepted for a different operation"
            )
        if row["request_digest"] != request_digest:
            raise BrainValidationError("operation_id was already accepted with a different request")
        return row

    @staticmethod
    def _record_operation(
        db: sqlite3.Connection,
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
        db.execute(
            """INSERT INTO engram_operations (
                tenant_id, owner_user_id, project_id, operation_id, operation_kind,
                request_digest, engram_id, outcome_revision
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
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

    @staticmethod
    def _archived_identity_exists(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        source_hash: str,
    ) -> bool:
        return (
            db.execute(
                """SELECT 1 FROM engrams AS engram JOIN engram_revisions AS revision
                   ON revision.engram_id = engram.engram_id
                  AND revision.revision = engram.current_revision
                   WHERE engram.tenant_id = ? AND engram.owner_user_id = ?
                     AND engram.project_id = ? AND engram.lifecycle = 'archived'
                     AND revision.source_hash = ?""",
                (tenant_id, user_id, project_id, source_hash),
            ).fetchone()
            is not None
        )

    @staticmethod
    def _active_content_hash_exists(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        content_hash: str,
    ) -> bool:
        return (
            db.execute(
                """SELECT 1 FROM engrams WHERE tenant_id = ? AND owner_user_id = ?
                   AND project_id = ? AND lifecycle = 'active'
                   AND active_content_hash = ?""",
                (tenant_id, user_id, project_id, content_hash),
            ).fetchone()
            is not None
        )


__all__ = ("EngramOperationLedgerMixin",)
