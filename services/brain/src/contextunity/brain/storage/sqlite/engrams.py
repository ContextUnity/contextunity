"""SQLite persistence for current, revisioned curated Engrams."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from uuid import uuid4

from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import (
    EngramCommand,
    EngramGovernanceState,
    EngramMaterializationState,
    EngramRecord,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramResolvedDependencies
from contextunity.brain.engrams.edge_evidence import EngramVerifiedSubject, sqlite_dependencies
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.engrams.provenance import replacement_is_nonexpanding

from .engram_dependencies import EngramDependenciesMixin
from .engram_operation_ledger import EngramOperationLedgerMixin
from .engram_record_rows import EngramRecordRowsMixin
from .engram_snapshot_pins import resolve_sqlite_command_dependencies


class EngramsMixin(EngramOperationLedgerMixin, EngramRecordRowsMixin, EngramDependenciesMixin):
    """Implement local Engram curation against current immutable Cell manifests."""

    @staticmethod
    def _content_hash(command: EngramCommand) -> str:
        return hashlib.sha256(command.markdown.encode("utf-8")).hexdigest()

    def _validate_record_dependencies(
        self,
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str | None,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
    ) -> EngramResolvedDependencies:
        self._reject_redacted_source_content(
            db, tenant_id=tenant_id, linked_cell_ids=record.linked_cell_ids
        )
        resolved = sqlite_dependencies(
            db,
            tenant_id=tenant_id,
            user_id=user_id,
            subject=subject,
            linked_cell_ids=record.linked_cell_ids,
            evidence_refs=record.evidence_refs,
        )
        if resolved.provenance != record.provenance:
            raise BrainValidationError("Engram dependency provenance is no longer current")
        return resolved

    @staticmethod
    def _reject_redacted_source_content(
        db: sqlite3.Connection, *, tenant_id: str, linked_cell_ids: tuple[object, ...]
    ) -> None:
        placeholders = ", ".join("?" for _ in linked_cell_ids)
        row = db.execute(
            f"""SELECT 1 FROM cells AS cell
                JOIN cell_sources AS source
                  ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
                WHERE cell.tenant_id = ? AND cell.id IN ({placeholders})
                  AND source.redaction_status = 'redacted' LIMIT 1""",
            (tenant_id, *(str(cell_id) for cell_id in linked_cell_ids)),
        ).fetchone()
        if row is not None:
            raise BrainValidationError("redacted source content cannot curate an Engram")

    async def curate_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        command: EngramCommand,
        owner: EngramOwner | None = None,
        operation_commit: EngramOperationCommit | None = None,
    ) -> EngramRecord:
        """Persist one current receipt or return an authorized current replay."""
        if owner is None:
            if user_id is None:
                raise BrainValidationError("user Engram curation requires a user row key")
            owner = EngramOwner(tenant_id, "user", user_id, project_id)
        if owner.tenant_id != tenant_id or owner.project_id != project_id:
            raise BrainValidationError("Engram owner does not match storage row keys")
        if user_id != owner.owner_user_id:
            raise BrainValidationError("Engram owner does not match storage row keys")
        subject.assert_owner(
            tenant_id=tenant_id,
            user_id=owner.owner_user_id,
            project_id=project_id,
        )
        if owner.kind == "user":
            if operation_commit is not None:
                raise BrainValidationError("user Engram curation cannot commit a service receipt")
        elif operation_commit is None:
            raise BrainValidationError(
                "service Engram curation requires its running operation receipt"
            )
        if operation_commit is not None:
            operation_commit.validate_owner(owner)
            if operation_commit.operation_id != command.operation_id:
                raise BrainValidationError("Engram operation commit does not match its command")
        digest = command.canonical_digest()
        operation_kind = "supersede" if command.previous_engram_id is not None else "curate"
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if operation_commit is not None:
                from contextunity.brain.storage.engram_operation_receipts import (
                    operation_output_digest,
                )
                from contextunity.brain.storage.sqlite.engram_operation_receipts import (
                    load_committed_engram_operation_sqlite,
                )

                committed = load_committed_engram_operation_sqlite(
                    db,
                    owner=owner,
                    operation_commit=operation_commit,
                )
                if committed is not None:
                    committed_engram_id, committed_revision, expected_output_digest = committed
                    committed_row = self._authorized_owned_current_row(
                        db,
                        owner=owner,
                        engram_id=committed_engram_id,
                    )
                    if (
                        committed_row is None
                        or self._required_revision(committed_row, "revision") != committed_revision
                    ):
                        raise BrainValidationError("committed service Engram replay is unavailable")
                    committed_record = self._record_from_row(db, committed_row)
                    if operation_output_digest(committed_record) != expected_output_digest:
                        raise BrainValidationError(
                            "committed service Engram replay digest is invalid"
                        )
                    resolved = self._validate_record_dependencies(
                        db,
                        tenant_id=tenant_id,
                        user_id=owner.owner_user_id,
                        subject=subject,
                        record=committed_record,
                    )
                    _ = self._verified_edge_rows(
                        db, tenant_id, subject, committed_record, resolved=resolved
                    )
                    return committed_record
            replay = (
                self._operation_replay(
                    db,
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    project_id=project_id,
                    operation_id=str(command.operation_id),
                    operation_kind=operation_kind,
                    request_digest=digest,
                )
                if owner.kind == "user"
                else None
            )
            if replay is not None:
                row = self._authorized_current_row(
                    db,
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    project_id=project_id,
                    engram_id=self._required_text(replay, "engram_id"),
                )
                if row is None or self._required_revision(
                    replay, "outcome_revision"
                ) != self._required_revision(row, "revision"):
                    raise BrainValidationError("accepted Engram replay is unavailable")
                record = self._record_from_row(db, row)
                resolved = self._validate_record_dependencies(
                    db,
                    tenant_id=tenant_id,
                    user_id=owner.owner_user_id,
                    subject=subject,
                    record=record,
                )
                _ = self._verified_edge_rows(db, tenant_id, subject, record, resolved=resolved)
                return record
            self._reject_redacted_source_content(
                db, tenant_id=tenant_id, linked_cell_ids=command.linked_cell_ids
            )
            resolved = resolve_sqlite_command_dependencies(
                db,
                subject=subject,
                tenant_id=tenant_id,
                user_id=owner.owner_user_id,
                project_id=project_id,
                command=command,
            )
            provenance = resolved.provenance
            content_hash = self._content_hash(command)
            if self._archived_identity_exists(
                db,
                owner=owner,
                source_hash=provenance.source_hash,
            ):
                raise BrainValidationError("archived canonical evidence cannot generate an Engram")
            previous_revision: int | None = None
            previous_lifecycle: str | None = None
            previous_eligibility: str | None = None
            if command.previous_engram_id is not None:
                previous_revision = command.expected_revision
                if previous_revision is None:
                    raise BrainValidationError("previous Engram revision conflict")
                previous = db.execute(
                    """SELECT aggregate_revision, lifecycle, eligibility FROM engrams
                       WHERE tenant_id = ? AND engram_id = ? AND owner_kind = ? AND owner_id = ?
                         AND (? <> 'user' OR project_id = ?)""",
                    (
                        tenant_id,
                        str(command.previous_engram_id),
                        owner.kind,
                        owner.id,
                        owner.kind,
                        project_id,
                    ),
                ).fetchone()
                if (
                    previous is None
                    or self._required_revision(previous, "aggregate_revision") != previous_revision
                ):
                    raise BrainValidationError("previous Engram revision conflict")
                previous_lifecycle = self._required_text(previous, "lifecycle")
                previous_eligibility = self._required_text(previous, "eligibility")
                if (previous_lifecycle, previous_eligibility) != (
                    EngramMaterializationState.ACTIVE.value,
                    EngramGovernanceState.PROVISIONAL.value,
                ):
                    raise BrainValidationError("only an active Engram can be superseded")
                previous_row = (
                    self._authorized_current_row(
                        db,
                        tenant_id=tenant_id,
                        user_id=owner.id,
                        project_id=project_id,
                        engram_id=str(command.previous_engram_id),
                    )
                    if owner.kind == "user"
                    else self._authorized_owned_current_row(
                        db, owner=owner, engram_id=str(command.previous_engram_id)
                    )
                )
                if previous_row is None or not replacement_is_nonexpanding(
                    self._record_from_row(db, previous_row).provenance, provenance
                ):
                    raise BrainValidationError("supersession cannot expand scope or visibility")
            if command.previous_engram_id is None and self._active_content_hash_exists(
                db,
                owner=owner,
                content_hash=content_hash,
            ):
                raise BrainValidationError("an active Engram already has this content hash")
            cache_key = engram_cache_key(
                content_hash=content_hash,
                source_hash=provenance.source_hash,
                scope=provenance.scope,
                visibility=provenance.visibility,
                source_visibility=provenance.source_visibility,
                redaction_status=provenance.redaction_status,
                source_type=provenance.source_type,
                reviewer_state="not_required",
            )
            duplicate = db.execute(
                """
                SELECT 1 FROM engrams AS engram
                JOIN engram_revisions AS revision
                  ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
                WHERE engram.tenant_id = ? AND engram.lifecycle = 'active'
                  AND engram.owner_kind = ? AND engram.owner_id = ?
                  AND (? <> 'user' OR engram.project_id = ?)
                  AND revision.kind = ? AND revision.source_hash = ?
                  AND revision.scope_path IS ? AND revision.visibility = ?
                  AND (? IS NULL OR engram.engram_id <> ?)
                """,
                (
                    tenant_id,
                    owner.kind,
                    owner.id,
                    owner.kind,
                    project_id,
                    command.kind.value,
                    provenance.source_hash,
                    provenance.scope.path,
                    provenance.visibility,
                    str(command.previous_engram_id)
                    if command.previous_engram_id is not None
                    else None,
                    str(command.previous_engram_id)
                    if command.previous_engram_id is not None
                    else None,
                ),
            ).fetchone()
            if duplicate is not None:
                raise BrainValidationError(
                    "an active Engram has this provenance; explicit supersession is required"
                )
            if command.previous_engram_id is not None:
                if previous_revision is None:
                    raise BrainValidationError("previous Engram revision conflict")
                cursor = db.execute(
                    """UPDATE engrams SET aggregate_revision = ?, lifecycle = ?, eligibility = ?,
                       active_content_hash = NULL, updated_at = datetime('now') WHERE tenant_id = ?
                       AND engram_id = ? AND owner_kind = ? AND owner_id = ?
                       AND (? <> 'user' OR project_id = ?)
                       AND aggregate_revision = ? AND lifecycle = 'active'
                       AND eligibility = 'provisional'""",
                    (
                        previous_revision + 1,
                        EngramMaterializationState.SUPERSEDED.value,
                        EngramGovernanceState.PROVISIONAL.value,
                        tenant_id,
                        str(command.previous_engram_id),
                        owner.kind,
                        owner.id,
                        owner.kind,
                        project_id,
                        previous_revision,
                    ),
                )
                if cursor.rowcount != 1:
                    raise BrainValidationError("previous Engram revision conflict")
                if self._active_content_hash_exists(
                    db,
                    owner=owner,
                    content_hash=content_hash,
                ):
                    raise BrainValidationError("an active Engram already has this content hash")
            engram_id = str(uuid4())
            lifecycle = EngramMaterializationState.ACTIVE
            eligibility = EngramGovernanceState.PROVISIONAL
            confidence = min(command.submitted_confidence, 0.5)
            db.execute(
                "INSERT INTO engrams (engram_id, tenant_id, owner_kind, owner_id, owner_user_id, project_id, current_revision, lifecycle, eligibility, active_content_hash) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    engram_id,
                    tenant_id,
                    owner.kind,
                    owner.id,
                    owner.owner_user_id,
                    project_id,
                    lifecycle.value,
                    eligibility.value,
                    content_hash,
                ),
            )
            db.execute(
                """INSERT INTO engram_revisions (
                    engram_id, revision, tenant_id, kind, markdown, content_hash, source_hash,
                    lifecycle, eligibility, submitted_confidence, confidence, cap_policy_version, scope_path, visibility, source_visibility, redaction_status, source_type, reviewer_state, cache_key, cache_scope_mode, cache_scope_path, cache_stability, provenance
                ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    engram_id,
                    tenant_id,
                    command.kind.value,
                    command.markdown,
                    content_hash,
                    provenance.source_hash,
                    lifecycle.value,
                    eligibility.value,
                    command.submitted_confidence,
                    confidence,
                    "contextunity.engram-curation/v1",
                    provenance.scope.path,
                    provenance.visibility,
                    provenance.source_visibility,
                    provenance.redaction_status,
                    provenance.source_type,
                    "not_required",
                    cache_key,
                    provenance.scope.mode,
                    provenance.scope.path,
                    "source_bound",
                    json.dumps(
                        [provenance.model_dump(mode="json")], sort_keys=True, separators=(",", ":")
                    ),
                ),
            )
            db.executemany(
                "INSERT INTO engram_links (engram_id, revision, tenant_id, cell_id) VALUES (?, 1, ?, ?)",
                [
                    (engram_id, tenant_id, str(cell_id))
                    for cell_id in sorted(command.linked_cell_ids, key=str)
                ],
            )
            db.executemany(
                "INSERT INTO engram_evidence (engram_id, revision, tenant_id, ordinal, reference_json) VALUES (?, 1, ?, ?, ?)",
                [
                    (
                        engram_id,
                        tenant_id,
                        index,
                        json.dumps(reference.model_dump(mode="json"), sort_keys=True),
                    )
                    for index, reference in enumerate(command.evidence_refs)
                ],
            )
            self._persist_engram_dependencies(
                db,
                tenant_id=tenant_id,
                project_id=project_id,
                engram_id=engram_id,
                revision=1,
                resolved=resolved,
                subject=subject,
            )
            if owner.kind == "user":
                db.execute(
                    "INSERT INTO engram_replays (tenant_id, owner_user_id, project_id, operation_id, request_digest, engram_id, revision) VALUES (?, ?, ?, ?, ?, ?, 1)",
                    (tenant_id, owner.id, project_id, str(command.operation_id), digest, engram_id),
                )
            if command.previous_engram_id is not None:
                if (
                    previous_revision is None
                    or previous_lifecycle is None
                    or previous_eligibility is None
                ):
                    raise BrainValidationError("previous Engram revision conflict")
                revision = previous_revision + 1
                db.execute(
                    """INSERT INTO engram_transitions (
                        engram_id, revision, tenant_id, operation_id, request_digest, transition,
                        expected_revision, previous_lifecycle, previous_eligibility, lifecycle,
                        eligibility, successor_engram_id
                    ) VALUES (?, ?, ?, ?, ?, 'supersede', ?, ?, ?, ?, ?, ?)""",
                    (
                        str(command.previous_engram_id),
                        revision,
                        tenant_id,
                        str(command.operation_id),
                        digest,
                        previous_revision,
                        previous_lifecycle,
                        previous_eligibility,
                        EngramMaterializationState.SUPERSEDED.value,
                        EngramGovernanceState.PROVISIONAL.value,
                        engram_id,
                    ),
                )
            if operation_commit is None:
                self._record_operation(
                    db,
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    project_id=project_id,
                    operation_id=str(command.operation_id),
                    operation_kind=operation_kind,
                    request_digest=digest,
                    engram_id=engram_id,
                    outcome_revision=1,
                )
            row = (
                self._authorized_current_row(
                    db,
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    project_id=project_id,
                    engram_id=engram_id,
                )
                if owner.kind == "user"
                else self._authorized_owned_current_row(db, owner=owner, engram_id=engram_id)
            )
            if row is None:
                raise BrainValidationError("Engram write did not produce a readable revision")
            record = self._record_from_row(db, row)
            if operation_commit is not None:
                from contextunity.brain.storage.sqlite.engram_operation_receipts import (
                    commit_engram_operation_sqlite,
                )

                commit_engram_operation_sqlite(
                    db,
                    owner=owner,
                    operation_commit=operation_commit,
                    record=record,
                )
            return record

    async def curate_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        command: EngramCommand,
        operation_commit: EngramOperationCommit,
    ) -> EngramRecord:
        """Commit a Project/Tenant Engram and its receipt in one SQLite transaction."""
        return await self.curate_engram(
            subject=subject,
            tenant_id=owner.tenant_id,
            user_id=owner.owner_user_id,
            project_id=owner.project_id,
            command=command,
            owner=owner,
            operation_commit=operation_commit,
        )

    @staticmethod
    def _authorized_owned_current_row(
        db: sqlite3.Connection, *, owner: EngramOwner, engram_id: str
    ) -> sqlite3.Row | None:
        """Read one current service Engram by its exact tenant/owner key."""
        return db.execute(
            """SELECT revision.* FROM engrams AS engram
               JOIN engram_revisions AS revision
                 ON revision.engram_id = engram.engram_id
                AND revision.revision = engram.current_revision
               WHERE engram.tenant_id = ? AND engram.engram_id = ?
                 AND engram.owner_kind = ? AND engram.owner_id = ?
                 AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'""",
            (owner.tenant_id, engram_id, owner.kind, owner.id),
        ).fetchone()

    @staticmethod
    def _authorized_current_row(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
    ) -> sqlite3.Row | None:
        return db.execute(
            """
            SELECT revision.* FROM engrams AS engram
            JOIN engram_revisions AS revision
              ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
            WHERE engram.tenant_id = ? AND engram.engram_id = ?
              AND engram.owner_user_id = ? AND engram.project_id = ?
              AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'
            """,
            (tenant_id, engram_id, user_id, project_id),
        ).fetchone()


__all__ = ("EngramsMixin",)
