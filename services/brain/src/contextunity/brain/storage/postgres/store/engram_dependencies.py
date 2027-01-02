"""PostgreSQL typed Engram reverse-dependency persistence and lookup."""

from __future__ import annotations

from abc import ABC
from uuid import UUID

from contextunity.core.engram_view import EngramViewEvidenceCellEdge
from contextunity.core.engrams import EngramRecord
from psycopg.types.json import Jsonb

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyLookup,
    EngramDependencyTarget,
    EngramResolvedDependencies,
    dependency_rows,
)
from contextunity.brain.engrams.edge_evidence import postgres_dependencies
from contextunity.brain.engrams.edge_evidence_receipts import (
    ENGRAM_EDGE_RECEIPT_READ_LIMIT,
    EngramVerifiedSubject,
    decode_subject_receipts,
    materialize_view_edge_rows,
    owned_receipt_payloads,
    resolved_subject_receipts,
)

from .base import PostgresStoreBase
from .helpers import PgConnection, fetch_all_normalized


class EngramDependenciesMixin(PostgresStoreBase, ABC):
    """Own typed reverse-index writes in the enclosing tenant transaction."""

    async def _persist_engram_dependencies(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        project_id: str,
        engram_id: str,
        revision: int,
        resolved: EngramResolvedDependencies,
        subject: EngramVerifiedSubject | None = None,
    ) -> None:
        if subject is None and resolved.edge_dependencies:
            raise BrainValidationError("Engram CellEdge dependencies require a verified subject")
        rows = [
            (
                engram_id,
                revision,
                tenant_id,
                project_id,
                row.kind.value,
                row.dependency_id,
                row.source_id,
                row.source_revision_id,
                row.source_content_hash,
                row.source_manifest_hash,
                row.edge_revision_id,
                row.content_hash,
                row.source_cell_id,
                row.target_cell_id,
            )
            for row in dependency_rows(resolved)
        ]
        if rows:
            values = ", ".join(
                ["(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"] * len(rows)
            )
            _ = await conn.execute(
                f"""INSERT INTO engram_dependencies (
                    engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash,
                    edge_revision_id, content_hash, source_cell_id, target_cell_id
                ) VALUES {values}""".encode(),
                [value for row in rows for value in row],
            )
        if subject is not None:
            await EngramDependenciesMixin._persist_engram_subject_receipts(
                conn,
                tenant_id=tenant_id,
                engram_id=engram_id,
                revision=revision,
                subject=subject,
                resolved=resolved,
            )

    @staticmethod
    async def _persist_engram_subject_receipts(
        conn: PgConnection,
        *,
        tenant_id: str,
        engram_id: str,
        revision: int,
        subject: EngramVerifiedSubject,
        resolved: EngramResolvedDependencies,
    ) -> None:
        """Persist immutable CellEdge subject receipts in the enclosing revision transaction."""
        receipts = resolved_subject_receipts(
            subject=subject,
            provenance=resolved.provenance,
            edges=resolved.edge_dependencies,
            dependencies=resolved.current_dependencies,
        )
        if not receipts:
            return
        values = ", ".join(["(%s, %s, %s, %s, %s)"] * len(receipts))
        parameters: list[object] = []
        for receipt in receipts:
            payload = Jsonb(receipt.model_dump(mode="json"))
            parameters.extend((engram_id, revision, tenant_id, receipt.edge_id, payload))
        _ = await conn.execute(
            f"""INSERT INTO engram_edge_subject_receipts (
                engram_id, revision, tenant_id, edge_id, receipt_json
            ) VALUES {values}""".encode(),
            parameters,
        )

    @staticmethod
    async def _receipt_payloads(
        conn: PgConnection, tenant_id: str, subject: EngramVerifiedSubject, record: EngramRecord
    ) -> tuple[object, ...]:
        """Read one revision's bounded receipts after matching the subject to its persisted owner."""
        rows = await fetch_all_normalized(
            conn,
            """SELECT engram.owner_user_id, engram.project_id, receipt.edge_id, receipt.receipt_json
               FROM engrams AS engram LEFT JOIN engram_edge_subject_receipts AS receipt
                 ON receipt.tenant_id = engram.tenant_id AND receipt.engram_id = engram.engram_id
                AND receipt.revision = %(revision)s
               WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
               ORDER BY receipt.edge_id LIMIT %(receipt_limit)s""",
            {
                "tenant_id": tenant_id,
                "engram_id": str(record.engram_id),
                "revision": record.revision,
                "receipt_limit": ENGRAM_EDGE_RECEIPT_READ_LIMIT,
            },
        )
        return owned_receipt_payloads(rows, subject=subject, tenant_id=tenant_id)

    async def find_engram_dependents(
        self, *, tenant_id: str, lookup: EngramDependencyLookup, limit: int = 100
    ) -> tuple[EngramDependencyTarget, ...]:
        """Return at most ``limit`` immutable revisions for one exact dependency."""
        if not 1 <= limit <= 100:
            raise BrainValidationError("Engram dependency lookup limit is invalid")
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                """SELECT engram_id::text AS engram_id, revision FROM engram_dependencies
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND dependency_kind = %(kind)s AND dependency_id = %(dependency_id)s
                     AND source_id IS NOT DISTINCT FROM %(source_id)s
                     AND source_revision_id IS NOT DISTINCT FROM %(source_revision_id)s
                     AND source_content_hash IS NOT DISTINCT FROM %(source_content_hash)s
                     AND source_manifest_hash IS NOT DISTINCT FROM %(source_manifest_hash)s
                     AND edge_revision_id IS NOT DISTINCT FROM %(edge_revision_id)s
                     AND content_hash IS NOT DISTINCT FROM %(content_hash)s
                     AND source_cell_id IS NOT DISTINCT FROM %(source_cell_id)s
                     AND target_cell_id IS NOT DISTINCT FROM %(target_cell_id)s
                   ORDER BY engram_id, revision LIMIT %(limit)s""",
                {
                    "tenant_id": tenant_id,
                    "project_id": lookup.project_id,
                    "kind": lookup.kind.value,
                    "dependency_id": str(lookup.dependency_id),
                    "source_id": str(lookup.source_id) if lookup.source_id is not None else None,
                    "source_revision_id": str(lookup.source_revision_id)
                    if lookup.source_revision_id is not None
                    else None,
                    "source_content_hash": lookup.source_content_hash,
                    "source_manifest_hash": lookup.source_manifest_hash,
                    "edge_revision_id": str(lookup.edge_revision_id)
                    if lookup.edge_revision_id is not None
                    else None,
                    "content_hash": lookup.content_hash,
                    "source_cell_id": str(lookup.source_cell_id)
                    if lookup.source_cell_id is not None
                    else None,
                    "target_cell_id": str(lookup.target_cell_id)
                    if lookup.target_cell_id is not None
                    else None,
                    "limit": limit,
                },
            )
        try:
            return tuple(
                EngramDependencyTarget(
                    engram_id=UUID(_required_text(row, "engram_id")),
                    revision=_required_revision(row),
                )
                for row in rows
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram dependency lookup is invalid") from exc

    async def materialize_engram_view_edge_rows(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        record: EngramRecord,
    ) -> tuple[EngramViewEvidenceCellEdge, ...]:
        """Materialize exact View rows from receipts matching current owner-bound evidence."""
        async with await self.tenant_connection(
            tenant_id, subject.owner_user_id, repeatable_read=True
        ) as conn:
            payloads = await self._receipt_payloads(conn, tenant_id, subject, record)
            resolved = await postgres_dependencies(
                conn,
                subject=subject,
                tenant_id=tenant_id,
                user_id=subject.owner_user_id,
                linked_cell_ids=record.linked_cell_ids,
                evidence_refs=record.evidence_refs,
                lock=False,
            )
        return materialize_view_edge_rows(
            subject=subject,
            record=record,
            resolved=resolved,
            receipts=decode_subject_receipts(payloads),
        )

    @staticmethod
    async def _verified_edge_rows(
        conn: PgConnection,
        tenant_id: str,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        *,
        resolved: EngramResolvedDependencies,
        receipts_optional: bool = False,
    ) -> tuple[EngramViewEvidenceCellEdge, ...]:
        """Require persisted receipts to equal those the resolved current evidence produces.

        ``receipts_optional`` admits a draft stored before proposals wrote receipts: it has none
        and yields no rows. A partial or different set is still rejected.
        """
        payloads = await EngramDependenciesMixin._receipt_payloads(conn, tenant_id, subject, record)
        if receipts_optional and not payloads:
            return ()
        return materialize_view_edge_rows(
            subject=subject,
            record=record,
            resolved=resolved,
            receipts=decode_subject_receipts(payloads),
        )


def _required_text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str):
        return value
    raise ValueError(field)


def _required_revision(row: dict[str, object]) -> int:
    value = row.get("revision")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    raise ValueError("revision")


__all__ = ("EngramDependenciesMixin",)
