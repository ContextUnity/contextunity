"""SQLite persistence for Brain-owned resumable consolidation run state."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from contextunity.core.consolidation import (
    ConsolidationEvidenceSnapshot,
    ConsolidationRequest,
    ConsolidationRun,
)

from contextunity.brain.consolidation.evidence_snapshot import materialize_sqlite_evidence_snapshot
from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.consolidation.snapshots import StoredConsolidationEvidenceSnapshot
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject

from .codecs import json_dict_field, json_dumps, sqlite_cell
from .connection import SqliteConnectionMixin


class ConsolidationRunsMixin(SqliteConnectionMixin):
    """Store exact owner/request identity separately from the public run view."""

    @staticmethod
    def _decode_record(row: sqlite3.Row) -> StoredConsolidationRun:
        try:
            record = StoredConsolidationRun(
                tenant_id=str(sqlite_cell(row, "tenant_id")),
                user_id=str(sqlite_cell(row, "owner_user_id")),
                project_id=str(sqlite_cell(row, "project_id")),
                request=ConsolidationRequest.model_validate(
                    json_dict_field(sqlite_cell(row, "request_json"))
                ),
                run=ConsolidationRun.model_validate(json_dict_field(sqlite_cell(row, "run_json"))),
            )
        except ValueError as exc:
            raise BrainValidationError("stored consolidation run is malformed") from exc
        identity = (
            str(sqlite_cell(row, "run_id")),
            str(sqlite_cell(row, "operation_id")),
            str(sqlite_cell(row, "request_digest")),
            str(sqlite_cell(row, "status")),
        )
        expected = (
            str(record.run.run_id),
            str(record.request.operation_id),
            record.run.request_digest,
            record.run.status,
        )
        if identity != expected:
            raise BrainValidationError("stored consolidation run identity is malformed")
        return record

    async def create_or_get_consolidation_run(
        self,
        record: StoredConsolidationRun,
    ) -> StoredConsolidationRun:
        """Create one operation ledger row or return its exact idempotent replay."""
        with self._get_connection() as db:
            db.execute(
                """
                INSERT INTO consolidation_runs (
                    run_id, tenant_id, owner_user_id, project_id, operation_id,
                    request_digest, status, request_json, run_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT DO NOTHING
                """,
                (
                    str(record.run.run_id),
                    record.tenant_id,
                    record.user_id,
                    record.project_id,
                    str(record.request.operation_id),
                    record.run.request_digest,
                    record.run.status,
                    json_dumps(record.request.model_dump(mode="json")),
                    json_dumps(record.run.model_dump(mode="json")),
                ),
            )
            row: object = db.execute(
                """
                SELECT run_id, tenant_id, owner_user_id, project_id, operation_id,
                       request_digest, status, request_json, run_json
                FROM consolidation_runs
                WHERE tenant_id = ? AND owner_user_id = ? AND project_id = ? AND operation_id = ?
                """,
                (
                    record.tenant_id,
                    record.user_id,
                    record.project_id,
                    str(record.request.operation_id),
                ),
            ).fetchone()
        if not isinstance(row, sqlite3.Row):
            raise BrainValidationError("consolidation operation create-or-replay is unavailable")
        replay = self._decode_record(row)
        if replay.run.request_digest != record.run.request_digest:
            raise BrainValidationError(
                "consolidation operation conflicts with its original request"
            )
        return replay

    async def get_consolidation_run(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        run_id: UUID,
    ) -> StoredConsolidationRun | None:
        """Read one exact owner-bound run; foreign rows remain absent."""
        with self._get_connection() as db:
            row: object = db.execute(
                """
                SELECT run_id, tenant_id, owner_user_id, project_id, operation_id,
                       request_digest, status, request_json, run_json
                FROM consolidation_runs
                WHERE tenant_id = ? AND owner_user_id = ? AND project_id = ? AND run_id = ?
                """,
                (tenant_id, user_id, project_id, str(run_id)),
            ).fetchone()
        if row is None:
            return None
        if not isinstance(row, sqlite3.Row):
            raise BrainValidationError("stored consolidation run is unavailable")
        return self._decode_record(row)

    async def update_consolidation_run(self, record: StoredConsolidationRun) -> None:
        """Replace public state only when the immutable owner/request identity matches."""
        with self._get_connection() as db:
            cursor = db.execute(
                """
                UPDATE consolidation_runs
                SET status = ?, run_json = ?
                WHERE run_id = ? AND tenant_id = ? AND owner_user_id = ? AND project_id = ?
                  AND operation_id = ? AND request_digest = ?
                """,
                (
                    record.run.status,
                    json_dumps(record.run.model_dump(mode="json")),
                    str(record.run.run_id),
                    record.tenant_id,
                    record.user_id,
                    record.project_id,
                    str(record.request.operation_id),
                    record.run.request_digest,
                ),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError(
                    "consolidation run update lost its immutable ledger identity"
                )

    @staticmethod
    def _decode_snapshot(row: sqlite3.Row) -> StoredConsolidationEvidenceSnapshot:
        try:
            record = StoredConsolidationEvidenceSnapshot(
                tenant_id=str(sqlite_cell(row, "tenant_id")),
                user_id=str(sqlite_cell(row, "owner_user_id")),
                project_id=str(sqlite_cell(row, "project_id")),
                request_digest=str(sqlite_cell(row, "request_digest")),
                snapshot=ConsolidationEvidenceSnapshot.model_validate(
                    json_dict_field(sqlite_cell(row, "snapshot_json"))
                ),
            )
        except ValueError as exc:
            raise BrainValidationError(
                "stored consolidation evidence snapshot is malformed"
            ) from exc
        identity = (
            str(sqlite_cell(row, "run_id")),
            str(sqlite_cell(row, "snapshot_id")),
            str(sqlite_cell(row, "tenant_id")),
            str(sqlite_cell(row, "project_id")),
            str(sqlite_cell(row, "request_digest")),
        )
        expected = (
            str(record.snapshot.run_id),
            str(record.snapshot.snapshot_id),
            record.snapshot.tenant_id,
            record.snapshot.project_id,
            record.snapshot.request_digest,
        )
        if identity != expected:
            raise BrainValidationError(
                "stored consolidation evidence snapshot identity is malformed"
            )
        return record

    @classmethod
    def _snapshot_record_for_persisted_run(
        cls,
        db: sqlite3.Connection,
        *,
        run: StoredConsolidationRun,
        snapshot: ConsolidationEvidenceSnapshot,
    ) -> StoredConsolidationEvidenceSnapshot:
        """Fence a snapshot to the durable parent row, never a caller envelope."""
        requested = StoredConsolidationEvidenceSnapshot.for_run(run=run, snapshot=snapshot)
        row: object = db.execute(
            """
            SELECT run_id, tenant_id, owner_user_id, project_id, operation_id,
                   request_digest, status, request_json, run_json
            FROM consolidation_runs
            WHERE run_id = ?
            """,
            (str(snapshot.run_id),),
        ).fetchone()
        if not isinstance(row, sqlite3.Row):
            raise BrainValidationError("consolidation snapshot parent run is unavailable")
        parent = cls._decode_record(row)
        if (
            parent.tenant_id,
            parent.user_id,
            parent.project_id,
            parent.run.request_digest,
        ) != (
            requested.tenant_id,
            requested.user_id,
            requested.project_id,
            requested.request_digest,
        ):
            raise BrainValidationError(
                "consolidation snapshot envelope does not match its durable parent identity"
            )
        authoritative = StoredConsolidationEvidenceSnapshot.for_run(run=parent, snapshot=snapshot)
        return authoritative

    async def create_or_get_consolidation_evidence_snapshot(
        self,
        *,
        run: StoredConsolidationRun,
        snapshot: ConsolidationEvidenceSnapshot,
    ) -> ConsolidationEvidenceSnapshot:
        """Append one exact Brain-prepared snapshot or return its immutable replay."""
        with self._get_connection() as db:
            requested = self._snapshot_record_for_persisted_run(
                db,
                run=run,
                snapshot=snapshot,
            )
            db.execute(
                """
                INSERT INTO consolidation_evidence_snapshots (
                    run_id, tenant_id, owner_user_id, project_id, request_digest,
                    snapshot_id, snapshot_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (run_id) DO NOTHING
                """,
                (
                    str(snapshot.run_id),
                    requested.tenant_id,
                    requested.user_id,
                    requested.project_id,
                    requested.request_digest,
                    str(snapshot.snapshot_id),
                    json_dumps(snapshot.model_dump(mode="json")),
                ),
            )
            row: object = db.execute(
                """
                SELECT run_id, tenant_id, owner_user_id, project_id, request_digest,
                       snapshot_id, snapshot_json
                FROM consolidation_evidence_snapshots
                WHERE run_id = ?
                """,
                (str(snapshot.run_id),),
            ).fetchone()
        if not isinstance(row, sqlite3.Row):
            raise BrainValidationError(
                "consolidation evidence snapshot create-or-replay is unavailable"
            )
        replay = self._decode_snapshot(row)
        if replay != requested:
            raise BrainValidationError(
                "consolidation evidence snapshot conflicts with its immutable original"
            )
        return replay.snapshot

    async def materialize_consolidation_evidence_snapshot(
        self,
        *,
        subject: EngramVerifiedSubject,
        run: StoredConsolidationRun,
        snapshot_id: UUID,
    ) -> ConsolidationEvidenceSnapshot:
        """Resolve the exact owner-visible evidence before it crosses to Worker."""
        with self._get_connection() as db:
            return materialize_sqlite_evidence_snapshot(
                db,
                subject=subject,
                record=run,
                snapshot_id=snapshot_id,
            )

    async def get_consolidation_evidence_snapshot(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        run_id: UUID,
    ) -> ConsolidationEvidenceSnapshot | None:
        """Read one exact owner-bound snapshot; foreign rows remain absent."""
        with self._get_connection() as db:
            row: object = db.execute(
                """
                SELECT run_id, tenant_id, owner_user_id, project_id, request_digest,
                       snapshot_id, snapshot_json
                FROM consolidation_evidence_snapshots
                WHERE tenant_id = ? AND owner_user_id = ? AND project_id = ? AND run_id = ?
                """,
                (tenant_id, user_id, project_id, str(run_id)),
            ).fetchone()
        if row is None:
            return None
        if not isinstance(row, sqlite3.Row):
            raise BrainValidationError("stored consolidation evidence snapshot is unavailable")
        return self._decode_snapshot(row).snapshot


__all__ = ("ConsolidationRunsMixin",)
