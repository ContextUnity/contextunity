"""SQLite owner for internal terminal Engram lifecycle transitions."""

from __future__ import annotations

import sqlite3

from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramGovernanceState,
    EngramMaterializationState,
    EngramRecord,
    RejectEngramInput,
)

from contextunity.brain.core.exceptions import BrainValidationError

from .engram_history import EngramHistoryMixin


class EngramTransitionsMixin(EngramHistoryMixin):
    """Persist closed archive/reject actions without rewriting immutable content."""

    async def archive_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: ArchiveEngramInput,
    ) -> EngramRecord:
        """Archive only an active/provisional or draft/review-required aggregate."""
        return await self._transition(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
            transition="archive",
            lifecycle=EngramMaterializationState.ARCHIVED,
            allowed_states=frozenset(
                {
                    (
                        EngramMaterializationState.ACTIVE.value,
                        EngramGovernanceState.PROVISIONAL.value,
                    ),
                    (
                        EngramMaterializationState.DRAFT.value,
                        EngramGovernanceState.REVIEW_REQUIRED.value,
                    ),
                }
            ),
        )

    async def reject_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: RejectEngramInput,
    ) -> EngramRecord:
        """Reject only a draft/review-required aggregate."""
        return await self._transition(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
            transition="reject",
            lifecycle=EngramMaterializationState.REJECTED,
            allowed_states=frozenset(
                {
                    (
                        EngramMaterializationState.DRAFT.value,
                        EngramGovernanceState.REVIEW_REQUIRED.value,
                    )
                }
            ),
        )

    async def _transition(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: ArchiveEngramInput | RejectEngramInput,
        transition: str,
        lifecycle: EngramMaterializationState,
        allowed_states: frozenset[tuple[str, str]],
    ) -> EngramRecord:
        digest = command.canonical_digest()
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            replay = self._operation_replay(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(command.operation_id),
                operation_kind=transition,
                request_digest=digest,
            )
            if replay is not None:
                row = self._admin_row(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    engram_id=self._required_text(replay, "engram_id"),
                )
                if row is None or self._required_revision(
                    replay, "outcome_revision"
                ) != self._required_revision(row, "aggregate_revision"):
                    raise BrainValidationError("accepted Engram transition replay is unavailable")
                return self._terminal_record(row, db)
            aggregate = db.execute(
                """SELECT aggregate_revision, lifecycle, eligibility FROM engrams
                   WHERE tenant_id = ? AND engram_id = ? AND owner_user_id = ? AND project_id = ?""",
                (tenant_id, str(command.engram_id), user_id, project_id),
            ).fetchone()
            if aggregate is None:
                raise BrainValidationError("Engram terminal transition is unavailable")
            expected_revision = self._required_revision(aggregate, "aggregate_revision")
            previous_lifecycle = self._required_text(aggregate, "lifecycle")
            previous_eligibility = self._required_text(aggregate, "eligibility")
            if expected_revision != command.expected_revision:
                raise BrainValidationError("Engram terminal transition revision conflict")
            if (previous_lifecycle, previous_eligibility) not in allowed_states:
                raise BrainValidationError("Engram terminal transition is unavailable")
            revision = expected_revision + 1
            cursor = db.execute(
                """UPDATE engrams SET aggregate_revision = ?, lifecycle = ?, active_content_hash = NULL, updated_at = datetime('now')
                   WHERE tenant_id = ? AND engram_id = ? AND aggregate_revision = ?""",
                (revision, lifecycle.value, tenant_id, str(command.engram_id), expected_revision),
            )
            if cursor.rowcount != 1:
                raise BrainValidationError("Engram terminal transition revision conflict")
            db.execute(
                """INSERT INTO engram_transitions (
                    engram_id, revision, tenant_id, operation_id, request_digest, transition,
                    expected_revision, previous_lifecycle, previous_eligibility, lifecycle, eligibility
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(command.engram_id),
                    revision,
                    tenant_id,
                    str(command.operation_id),
                    digest,
                    transition,
                    expected_revision,
                    previous_lifecycle,
                    previous_eligibility,
                    lifecycle.value,
                    previous_eligibility,
                ),
            )
            row = self._admin_row(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                engram_id=str(command.engram_id),
            )
            if row is None:
                raise BrainValidationError("Engram terminal transition did not produce a receipt")
            self._record_operation(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(command.operation_id),
                operation_kind=transition,
                request_digest=digest,
                engram_id=str(command.engram_id),
                outcome_revision=revision,
            )
            return self._terminal_record(row, db)

    def _terminal_record(self, row: sqlite3.Row, db: sqlite3.Connection) -> EngramRecord:
        record = self._record_from_row(db, row)
        lifecycle = self._required_text(row, "aggregate_lifecycle")
        eligibility = self._required_text(row, "aggregate_eligibility")
        return record.model_copy(
            update={
                "revision": self._required_revision(row, "aggregate_revision"),
                "materialization_state": EngramMaterializationState(lifecycle),
                "governance_state": EngramGovernanceState(eligibility),
                "eligibility": record.eligibility.model_copy(
                    update={"eligible": False, "reason": eligibility}
                ),
            }
        )

    @staticmethod
    def _admin_row(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
    ) -> sqlite3.Row | None:
        return db.execute(
            """
            SELECT revision.*, engram.aggregate_revision,
                   engram.lifecycle AS aggregate_lifecycle,
                   engram.eligibility AS aggregate_eligibility
            FROM engrams AS engram
            JOIN engram_revisions AS revision
              ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
            WHERE engram.tenant_id = ? AND engram.engram_id = ?
              AND engram.owner_user_id = ? AND engram.project_id = ?
            """,
            (tenant_id, engram_id, user_id, project_id),
        ).fetchone()


__all__ = ("EngramTransitionsMixin",)
