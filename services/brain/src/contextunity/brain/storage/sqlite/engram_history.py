"""SQLite metadata-only internal Engram lifecycle history reads."""

from __future__ import annotations

import sqlite3

from contextunity.core.engrams import (
    EngramHistoryEntry,
    EngramHistoryQuery,
    EngramQuery,
    EngramRecord,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.engrams.provenance import scope_allows_provenance

from .engrams import EngramsMixin


class EngramHistoryMixin(EngramsMixin):
    """Read bounded aggregate history without widening normal Engram visibility."""

    async def get_engram_history(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        query: EngramHistoryQuery,
    ) -> tuple[EngramHistoryEntry, ...]:
        """Return metadata-only history for one exact subject-authorized aggregate."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        with self._get_connection() as db:
            aggregate = db.execute(
                """SELECT 1 FROM engrams WHERE tenant_id = ? AND engram_id = ?
                   AND owner_user_id = ? AND project_id = ?""",
                (tenant_id, engram_id, user_id, project_id),
            ).fetchone()
            if aggregate is None:
                return ()
            creation = db.execute(
                """SELECT engram.engram_id, 1 AS aggregate_revision, 'create' AS transition,
                   NULL AS previous_aggregate_revision, NULL AS previous_lifecycle,
                   NULL AS previous_eligibility, revision.lifecycle, revision.eligibility,
                   NULL AS successor_engram_id, replay.operation_id, replay.request_digest
                   FROM engrams AS engram
                   JOIN engram_revisions AS revision
                     ON revision.engram_id = engram.engram_id AND revision.revision = 1
                   JOIN engram_replays AS replay
                     ON replay.tenant_id = engram.tenant_id AND replay.engram_id = engram.engram_id
                     AND replay.revision = 1
                   WHERE engram.tenant_id = ? AND engram.engram_id = ?
                     AND engram.owner_user_id = ? AND engram.project_id = ?
                   LIMIT 2""",
                (tenant_id, engram_id, user_id, project_id),
            ).fetchall()
            if len(creation) != 1:
                raise BrainValidationError("persisted Engram creation history is invalid")
            transitions = db.execute(
                """SELECT engram_id, revision AS aggregate_revision, transition,
                   expected_revision AS previous_aggregate_revision,
                   previous_lifecycle, previous_eligibility, lifecycle, eligibility,
                   successor_engram_id, operation_id, request_digest
                   FROM engram_transitions
                   WHERE tenant_id = ? AND engram_id = ?
                   ORDER BY revision ASC LIMIT ?""",
                (tenant_id, engram_id, query.limit),
            ).fetchall()
            entries = [self._history_entry(creation[0])]
            entries.extend(self._history_entry(row) for row in transitions)
            return tuple(entries[: query.limit])

    async def get_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None:
        """Read one authorized active/provisional Engram with current dependencies."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        with self._get_connection() as db:
            row = self._authorized_current_row(
                db, tenant_id=tenant_id, user_id=user_id, project_id=project_id, engram_id=engram_id
            )
            if row is None:
                return None
            record = self._record_from_row(db, row)
            try:
                self._validate_record_dependencies(
                    db, tenant_id=tenant_id, user_id=user_id, subject=subject, record=record
                )
            except BrainValidationError:
                return None
            if scope is not None and not scope_allows_provenance(scope, record.provenance):
                return None
            return record

    async def get_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None:
        """Read one current service record without using user or publisher identity as owner."""
        if owner.kind == "user":
            raise BrainValidationError("service Engram reads require a project or tenant owner")
        subject.assert_owner(
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
        )
        with self._get_connection() as db:
            row = self._authorized_owned_current_row(db, owner=owner, engram_id=engram_id)
            if row is None:
                return None
            record = self._record_from_row(db, row)
            try:
                self._validate_record_dependencies(
                    db,
                    tenant_id=owner.tenant_id,
                    user_id=None,
                    subject=subject,
                    record=record,
                )
            except BrainValidationError:
                return None
            if scope is not None and not scope_allows_provenance(scope, record.provenance):
                return None
            return record

    async def query_engrams(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        query: EngramQuery,
    ) -> tuple[EngramRecord, ...]:
        """Return only current subject-authorized Engrams within the requested scope."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        with self._get_connection() as db:
            cursor = db.execute(
                """SELECT revision.* FROM engrams AS engram
                   JOIN engram_revisions AS revision
                     ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
                   WHERE engram.tenant_id = ? AND engram.owner_user_id = ? AND engram.project_id = ?
                     AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'
                   ORDER BY engram.updated_at DESC, engram.engram_id""",
                (tenant_id, user_id, project_id),
            )
            records: list[EngramRecord] = []
            while len(records) < query.limit:
                rows = cursor.fetchmany(query.limit)
                if not rows:
                    break
                for row in rows:
                    record = self._record_from_row(db, row)
                    try:
                        self._validate_record_dependencies(
                            db, tenant_id=tenant_id, user_id=user_id, subject=subject, record=record
                        )
                    except BrainValidationError:
                        continue
                    if query.scope is None or scope_allows_provenance(
                        query.scope, record.provenance
                    ):
                        records.append(record)
                        if len(records) == query.limit:
                            break
            return tuple(records)

    def _history_entry(self, row: sqlite3.Row) -> EngramHistoryEntry:
        try:
            return EngramHistoryEntry.model_validate(
                {
                    "engram_id": self._required_text(row, "engram_id"),
                    "aggregate_revision": self._required_revision(row, "aggregate_revision"),
                    "transition": self._required_text(row, "transition"),
                    "previous_aggregate_revision": row["previous_aggregate_revision"],
                    "previous_materialization_state": row["previous_lifecycle"],
                    "previous_governance_state": row["previous_eligibility"],
                    "materialization_state": self._required_text(row, "lifecycle"),
                    "governance_state": self._required_text(row, "eligibility"),
                    "successor_engram_id": row["successor_engram_id"],
                    "operation_id": self._required_text(row, "operation_id"),
                    "request_digest": self._required_text(row, "request_digest"),
                }
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram history is invalid") from exc


__all__ = ("EngramHistoryMixin",)
