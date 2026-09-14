"""PostgreSQL persistence for Brain-owned resumable consolidation run state."""

from __future__ import annotations

import json
from collections.abc import Mapping
from uuid import UUID

from contextunity.core.consolidation import (
    ConsolidationEvidenceSnapshot,
    ConsolidationRequest,
    ConsolidationRun,
)
from contextunity.core.narrowing import is_heterogeneous_tuple
from contextunity.core.types import is_object_dict
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from contextunity.brain.consolidation.evidence_snapshot import (
    materialize_postgres_evidence_snapshot,
)
from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.consolidation.snapshots import StoredConsolidationEvidenceSnapshot
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject

from .base import PostgresStoreBase


class ConsolidationRunsMixin(PostgresStoreBase):
    """Store immutable owner/request identity and mutable public run state."""

    @staticmethod
    def _decode_payload(value: object, *, field: str) -> Mapping[str, object]:
        decoded = json.loads(value) if isinstance(value, str) else value
        if not is_object_dict(decoded):
            raise BrainValidationError(f"stored consolidation {field} is malformed")
        return decoded

    @classmethod
    def _decode_record(cls, row: object) -> StoredConsolidationRun:
        if not is_heterogeneous_tuple(row) or len(row) != 9:
            raise BrainValidationError("stored consolidation run is unavailable")
        (
            run_id,
            tenant_id,
            user_id,
            project_id,
            operation_id,
            request_digest,
            status,
            request_json,
            run_json,
        ) = row
        if (
            not isinstance(tenant_id, str)
            or not tenant_id
            or not isinstance(user_id, str)
            or not user_id
            or not isinstance(project_id, str)
            or not project_id
        ):
            raise BrainValidationError("stored consolidation owner keys are malformed")
        try:
            record = StoredConsolidationRun(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                request=ConsolidationRequest.model_validate(
                    cls._decode_payload(request_json, field="request")
                ),
                run=ConsolidationRun.model_validate(cls._decode_payload(run_json, field="run")),
            )
        except ValueError as exc:
            raise BrainValidationError("stored consolidation run is malformed") from exc
        identity = (str(run_id), str(operation_id), str(request_digest), str(status))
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
        """Atomically create a ledger row or return its exact authorized replay."""
        async with await self.tenant_connection(record.tenant_id, record.user_id) as conn:
            inserted: object = await (
                await conn.execute(
                    """
                    INSERT INTO consolidation_runs (
                        run_id, tenant_id, owner_user_id, project_id, operation_id,
                        request_digest, status, request_json, run_json
                    ) VALUES (
                        %(run_id)s, %(tenant_id)s, %(user_id)s, %(project_id)s, %(operation_id)s,
                        %(request_digest)s, %(status)s, %(request_json)s, %(run_json)s
                    )
                    ON CONFLICT (tenant_id, owner_user_id, project_id, operation_id) DO NOTHING
                    RETURNING run_id
                    """,
                    {
                        "run_id": str(record.run.run_id),
                        "tenant_id": record.tenant_id,
                        "user_id": record.user_id,
                        "project_id": record.project_id,
                        "operation_id": str(record.request.operation_id),
                        "request_digest": record.run.request_digest,
                        "status": record.run.status,
                        "request_json": Jsonb(record.request.model_dump(mode="json")),
                        "run_json": Jsonb(record.run.model_dump(mode="json")),
                    },
                )
            ).fetchone()
            if inserted is not None:
                return record
            row: object = await (
                await conn.execute(
                    """
                    SELECT run_id, tenant_id, owner_user_id, project_id, operation_id,
                           request_digest, status, request_json, run_json
                    FROM consolidation_runs
                    WHERE tenant_id = %(tenant_id)s AND owner_user_id = %(user_id)s
                      AND project_id = %(project_id)s AND operation_id = %(operation_id)s
                    FOR UPDATE
                    """,
                    {
                        "tenant_id": record.tenant_id,
                        "user_id": record.user_id,
                        "project_id": record.project_id,
                        "operation_id": str(record.request.operation_id),
                    },
                )
            ).fetchone()
        if row is None:
            raise BrainValidationError("consolidation operation replay is unavailable")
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
        """Read one exact owner-bound row under PostgreSQL RLS and app fencing."""
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            row: object = await (
                await conn.execute(
                    """
                    SELECT run_id, tenant_id, owner_user_id, project_id, operation_id,
                           request_digest, status, request_json, run_json
                    FROM consolidation_runs
                    WHERE tenant_id = %(tenant_id)s AND owner_user_id = %(user_id)s
                      AND project_id = %(project_id)s AND run_id = %(run_id)s
                    """,
                    {
                        "tenant_id": tenant_id,
                        "user_id": user_id,
                        "project_id": project_id,
                        "run_id": str(run_id),
                    },
                )
            ).fetchone()
        return self._decode_record(row) if row is not None else None

    async def update_consolidation_run(self, record: StoredConsolidationRun) -> None:
        """Update only the public state without widening the immutable ledger identity."""
        async with await self.tenant_connection(record.tenant_id, record.user_id) as conn:
            cursor = await conn.execute(
                """
                UPDATE consolidation_runs
                SET status = %(status)s, run_json = %(run_json)s
                WHERE run_id = %(run_id)s AND tenant_id = %(tenant_id)s
                  AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                  AND operation_id = %(operation_id)s AND request_digest = %(request_digest)s
                """,
                {
                    "status": record.run.status,
                    "run_json": Jsonb(record.run.model_dump(mode="json")),
                    "run_id": str(record.run.run_id),
                    "tenant_id": record.tenant_id,
                    "user_id": record.user_id,
                    "project_id": record.project_id,
                    "operation_id": str(record.request.operation_id),
                    "request_digest": record.run.request_digest,
                },
            )
            if cursor.rowcount != 1:
                raise BrainValidationError(
                    "consolidation run update lost its immutable ledger identity"
                )

    @classmethod
    def _decode_snapshot(cls, row: object) -> StoredConsolidationEvidenceSnapshot:
        if not is_heterogeneous_tuple(row) or len(row) != 7:
            raise BrainValidationError("stored consolidation evidence snapshot is unavailable")
        run_id, tenant_id, user_id, project_id, request_digest, snapshot_id, snapshot_json = row
        if (
            not isinstance(tenant_id, str)
            or not tenant_id
            or not isinstance(user_id, str)
            or not user_id
            or not isinstance(project_id, str)
            or not project_id
            or not isinstance(request_digest, str)
        ):
            raise BrainValidationError(
                "stored consolidation evidence snapshot owner keys are malformed"
            )
        try:
            record = StoredConsolidationEvidenceSnapshot(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                request_digest=request_digest,
                snapshot=ConsolidationEvidenceSnapshot.model_validate(
                    cls._decode_payload(snapshot_json, field="evidence snapshot")
                ),
            )
        except ValueError as exc:
            raise BrainValidationError(
                "stored consolidation evidence snapshot is malformed"
            ) from exc
        identity = (
            str(run_id),
            str(snapshot_id),
            tenant_id,
            project_id,
            request_digest,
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
    async def _snapshot_record_for_persisted_run(
        cls,
        conn: AsyncConnection[object],
        *,
        run: StoredConsolidationRun,
        snapshot: ConsolidationEvidenceSnapshot,
    ) -> StoredConsolidationEvidenceSnapshot:
        """Fence a snapshot to the durable parent row, never a caller envelope."""
        requested = StoredConsolidationEvidenceSnapshot.for_run(run=run, snapshot=snapshot)
        parent_row: object = await (
            await conn.execute(
                """
                SELECT run_id, tenant_id, owner_user_id, project_id, operation_id,
                       request_digest, status, request_json, run_json
                FROM consolidation_runs
                WHERE run_id = %(run_id)s
                FOR KEY SHARE
                """,
                {"run_id": str(snapshot.run_id)},
            )
        ).fetchone()
        if parent_row is None:
            raise BrainValidationError("consolidation snapshot parent run is unavailable")
        parent = cls._decode_record(parent_row)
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
        """Append one exact authorized snapshot or return its immutable owner-fenced replay."""
        supplied = StoredConsolidationEvidenceSnapshot.for_run(run=run, snapshot=snapshot)
        async with await self.tenant_connection(supplied.tenant_id, supplied.user_id) as conn:
            requested = await self._snapshot_record_for_persisted_run(
                conn,
                run=run,
                snapshot=snapshot,
            )
            await conn.execute(
                """
                INSERT INTO consolidation_evidence_snapshots (
                    run_id, tenant_id, owner_user_id, project_id, request_digest,
                    snapshot_id, snapshot_json
                ) VALUES (
                    %(run_id)s, %(tenant_id)s, %(user_id)s, %(project_id)s, %(request_digest)s,
                    %(snapshot_id)s, %(snapshot_json)s
                )
                ON CONFLICT (run_id) DO NOTHING
                """,
                {
                    "run_id": str(snapshot.run_id),
                    "tenant_id": requested.tenant_id,
                    "user_id": requested.user_id,
                    "project_id": requested.project_id,
                    "request_digest": requested.request_digest,
                    "snapshot_id": str(snapshot.snapshot_id),
                    "snapshot_json": Jsonb(snapshot.model_dump(mode="json")),
                },
            )
            row: object = await (
                await conn.execute(
                    """
                    SELECT run_id, tenant_id, owner_user_id, project_id, request_digest,
                           snapshot_id, snapshot_json
                    FROM consolidation_evidence_snapshots
                    WHERE tenant_id = %(tenant_id)s AND owner_user_id = %(user_id)s
                      AND project_id = %(project_id)s AND run_id = %(run_id)s
                    """,
                    {
                        "tenant_id": requested.tenant_id,
                        "user_id": requested.user_id,
                        "project_id": requested.project_id,
                        "run_id": str(snapshot.run_id),
                    },
                )
            ).fetchone()
        if row is None:
            raise BrainValidationError("consolidation evidence snapshot replay is unavailable")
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
        """Resolve evidence under the owning user's RLS-scoped transaction."""
        async with await self.tenant_connection(run.tenant_id, run.user_id) as conn:
            return await materialize_postgres_evidence_snapshot(
                conn,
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
        """Read one exact owner-bound snapshot under PostgreSQL RLS and app fencing."""
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            row: object = await (
                await conn.execute(
                    """
                    SELECT run_id, tenant_id, owner_user_id, project_id, request_digest,
                           snapshot_id, snapshot_json
                    FROM consolidation_evidence_snapshots
                    WHERE tenant_id = %(tenant_id)s AND owner_user_id = %(user_id)s
                      AND project_id = %(project_id)s AND run_id = %(run_id)s
                    """,
                    {
                        "tenant_id": tenant_id,
                        "user_id": user_id,
                        "project_id": project_id,
                        "run_id": str(run_id),
                    },
                )
            ).fetchone()
        return self._decode_snapshot(row).snapshot if row is not None else None


__all__ = ("ConsolidationRunsMixin",)
