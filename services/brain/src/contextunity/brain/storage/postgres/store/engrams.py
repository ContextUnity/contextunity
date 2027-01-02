"""PostgreSQL RLS-backed current Engram persistence."""

from __future__ import annotations

import hashlib
from abc import ABC
from uuid import uuid4

from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import EngramCommand, EngramRecord
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramResolvedDependencies
from contextunity.brain.engrams.edge_evidence import EngramVerifiedSubject, postgres_dependencies
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.engrams.provenance import replacement_is_nonexpanding

from ._cell_edges_common import (
    acquire_engram_identity_lock,
    acquire_engram_operation_lock,
    acquire_mutation_locks,
)
from .engram_dependencies import EngramDependenciesMixin
from .engram_operation_ledger import EngramOperationLedgerMixin
from .engram_record_rows import EngramRecordRowsMixin
from .engram_snapshot_pins import resolve_postgres_command_dependencies
from .helpers import PgConnection, fetch_all_normalized


class EngramsMixin(EngramOperationLedgerMixin, EngramRecordRowsMixin, EngramDependenciesMixin, ABC):
    @staticmethod
    def _content_hash(command: EngramCommand) -> str:
        return hashlib.sha256(command.markdown.encode("utf-8")).hexdigest()

    async def _validate_record(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        lock: bool = True,
    ) -> EngramResolvedDependencies:
        await self._reject_redacted_source_content(
            conn, tenant_id=tenant_id, linked_cell_ids=record.linked_cell_ids
        )
        resolved = await postgres_dependencies(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            subject=subject,
            linked_cell_ids=record.linked_cell_ids,
            evidence_refs=record.evidence_refs,
            lock=lock,
        )
        if resolved.provenance != record.provenance:
            raise BrainValidationError("Engram dependency provenance is no longer current")
        return resolved

    @staticmethod
    async def _reject_redacted_source_content(
        conn: PgConnection, *, tenant_id: str, linked_cell_ids: tuple[object, ...]
    ) -> None:
        rows = await fetch_all_normalized(
            conn,
            """SELECT 1 FROM cells AS cell
               JOIN cell_sources AS source
                 ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
               WHERE cell.tenant_id = %(tenant_id)s
                 AND cell.id = ANY(%(cell_ids)s::text[])
                 AND source.redaction_status = 'redacted' LIMIT 1""",
            {"tenant_id": tenant_id, "cell_ids": [str(cell_id) for cell_id in linked_cell_ids]},
        )
        if rows:
            raise BrainValidationError("redacted source content cannot curate an Engram")

    async def _authorized_row(
        self, conn: PgConnection, *, tenant_id: str, user_id: str, project_id: str, engram_id: str
    ) -> dict[str, object] | None:
        rows = await fetch_all_normalized(
            conn,
            """SELECT revision.* FROM engrams AS engram
               JOIN engram_revisions AS revision
                 ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
               WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
                 AND engram.owner_user_id = %(user_id)s AND engram.project_id = %(project_id)s
                 AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'""",
            {
                "tenant_id": tenant_id,
                "engram_id": engram_id,
                "user_id": user_id,
                "project_id": project_id,
            },
        )
        return rows[0] if len(rows) == 1 else None

    async def _authorized_owned_row(
        self, conn: PgConnection, *, owner: EngramOwner, engram_id: str
    ) -> dict[str, object] | None:
        """Read one active/provisional revision for an exact typed canonical owner."""
        if owner.kind == "user":
            raise BrainValidationError("service Engram reads require a project or tenant owner")
        rows = await fetch_all_normalized(
            conn,
            """SELECT revision.* FROM engrams AS engram
               JOIN engram_revisions AS revision
                 ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
               WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
                 AND engram.owner_kind = %(owner_kind)s AND engram.owner_id = %(owner_id)s
                 AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'""",
            {
                "tenant_id": owner.tenant_id,
                "engram_id": engram_id,
                "owner_kind": owner.kind,
                "owner_id": owner.id,
            },
        )
        return rows[0] if len(rows) == 1 else None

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
        """Persist one user Engram or atomically commit a typed service Engram receipt."""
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
            try:
                operation_commit.validate_owner(owner)
            except ValueError as exc:
                raise BrainValidationError(
                    "Engram operation commit does not match its owner"
                ) from exc
            if operation_commit.operation_id != command.operation_id:
                raise BrainValidationError("Engram operation commit does not match its command")
        digest = command.canonical_digest()
        operation_kind = "supersede" if command.previous_engram_id is not None else "curate"
        async with await self.tenant_connection(tenant_id, owner.owner_user_id) as conn:
            # Row locks cannot serialize a command whose replay row does not exist yet.
            await acquire_engram_operation_lock(
                conn, tenant_id=tenant_id, operation_id=str(command.operation_id)
            )
            if operation_commit is not None:
                from contextunity.brain.storage.engram_operation_receipts import (
                    operation_output_digest,
                )

                from .engram_operation_receipts import load_committed_engram_operation_postgres

                committed = await load_committed_engram_operation_postgres(
                    conn,
                    owner=owner,
                    operation_commit=operation_commit,
                )
                if committed is not None:
                    committed_engram_id, committed_revision, expected_output_digest = committed
                    committed_row = await self._authorized_owned_row(
                        conn,
                        owner=owner,
                        engram_id=committed_engram_id,
                    )
                    if (
                        committed_row is None
                        or self._positive_int(committed_row, "revision") != committed_revision
                    ):
                        raise BrainValidationError("committed service Engram replay is unavailable")
                    committed_record = await self._record(conn, committed_row)
                    if operation_output_digest(committed_record) != expected_output_digest:
                        raise BrainValidationError(
                            "committed service Engram replay digest is invalid"
                        )
                    # Row locks here could deadlock with a CellEdge revision; nothing is written.
                    resolved = await self._validate_record(
                        conn,
                        tenant_id=tenant_id,
                        user_id=owner.owner_user_id,
                        subject=subject,
                        record=committed_record,
                        lock=False,
                    )
                    _ = await self._verified_edge_rows(
                        conn, tenant_id, subject, committed_record, resolved=resolved
                    )
                    return committed_record
            replay = (
                await self._operation_replay(
                    conn,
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
                row = await self._authorized_row(
                    conn,
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    project_id=project_id,
                    engram_id=self._text(replay, "engram_id"),
                )
                if row is None or self._positive_int(
                    replay, "outcome_revision"
                ) != self._positive_int(row, "revision"):
                    raise BrainValidationError("accepted Engram replay is unavailable")
                record = await self._record(conn, row)
                resolved = await self._validate_record(
                    conn,
                    tenant_id=tenant_id,
                    user_id=owner.owner_user_id,
                    subject=subject,
                    record=record,
                )
                _ = await self._verified_edge_rows(
                    conn, tenant_id, subject, record, resolved=resolved
                )
                return record

            await self._reject_redacted_source_content(
                conn, tenant_id=tenant_id, linked_cell_ids=command.linked_cell_ids
            )
            resolved = await resolve_postgres_command_dependencies(
                conn,
                subject=subject,
                tenant_id=tenant_id,
                user_id=owner.owner_user_id,
                project_id=project_id,
                command=command,
            )
            provenance = resolved.provenance
            content_hash = self._content_hash(command)
            await acquire_engram_identity_lock(
                conn,
                tenant_id=tenant_id,
                user_id=owner.owner_user_id,
                project_id=project_id,
                source_hash=provenance.source_hash,
                owner_kind=owner.kind if owner.kind != "user" else None,
                owner_id=owner.id if owner.kind != "user" else None,
            )
            if await self._archived_identity_exists(
                conn,
                tenant_id=tenant_id,
                user_id=owner.owner_user_id,
                project_id=project_id,
                source_hash=provenance.source_hash,
                owner=owner,
            ):
                raise BrainValidationError("archived canonical evidence cannot generate an Engram")
            previous_revision: int | None = None
            previous_lifecycle: str | None = None
            previous_eligibility: str | None = None
            if command.previous_engram_id is not None:
                await acquire_mutation_locks(
                    conn, {f"engram-aggregate:{tenant_id}:{command.previous_engram_id}"}
                )
                previous_revision = command.expected_revision
                if previous_revision is None:
                    raise BrainValidationError("previous Engram revision conflict")
                previous = await fetch_all_normalized(
                    conn,
                    """SELECT aggregate_revision, lifecycle, eligibility FROM engrams
                       WHERE tenant_id = %(tenant_id)s AND engram_id::text = %(engram_id)s
                         AND owner_kind = %(owner_kind)s AND owner_id = %(owner_id)s
                         AND (%(owner_kind)s <> 'user' OR project_id = %(project_id)s)
                       FOR UPDATE""",
                    {
                        "tenant_id": tenant_id,
                        "engram_id": str(command.previous_engram_id),
                        "owner_kind": owner.kind,
                        "owner_id": owner.id,
                        "project_id": project_id,
                    },
                )
                if (
                    not previous
                    or self._positive_int(previous[0], "aggregate_revision") != previous_revision
                ):
                    raise BrainValidationError("previous Engram revision conflict")
                previous_lifecycle = self._text(previous[0], "lifecycle")
                previous_eligibility = self._text(previous[0], "eligibility")
                if (previous_lifecycle, previous_eligibility) != ("active", "provisional"):
                    raise BrainValidationError("only an active Engram can be superseded")
                previous_row = (
                    await self._authorized_row(
                        conn,
                        tenant_id=tenant_id,
                        user_id=owner.id,
                        project_id=project_id,
                        engram_id=str(command.previous_engram_id),
                    )
                    if owner.kind == "user"
                    else await self._authorized_owned_row(
                        conn, owner=owner, engram_id=str(command.previous_engram_id)
                    )
                )
                if previous_row is None or not replacement_is_nonexpanding(
                    (await self._record(conn, previous_row)).provenance, provenance
                ):
                    raise BrainValidationError("supersession cannot expand scope or visibility")

            if command.previous_engram_id is None and await self._active_content_hash_exists(
                conn,
                tenant_id=tenant_id,
                user_id=owner.owner_user_id,
                project_id=project_id,
                content_hash=content_hash,
                owner=owner,
            ):
                raise BrainValidationError("an active Engram already has this content hash")

            duplicate = await fetch_all_normalized(
                conn,
                """SELECT 1 FROM engrams AS engram JOIN engram_revisions AS revision
                   ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
                   WHERE engram.tenant_id = %(tenant_id)s AND engram.lifecycle = 'active'
                      AND engram.owner_kind = %(owner_kind)s AND engram.owner_id = %(owner_id)s
                      AND (%(owner_kind)s <> 'user' OR engram.project_id = %(project_id)s)
                      AND revision.kind = %(kind)s
                     AND revision.source_hash = %(source_hash)s
                     AND revision.scope_path IS NOT DISTINCT FROM %(scope_path)s::ltree
                     AND revision.visibility = %(visibility)s
                     AND (%(previous_id)s::uuid IS NULL OR engram.engram_id <> %(previous_id)s::uuid) FOR UPDATE""",
                {
                    "tenant_id": tenant_id,
                    "owner_kind": owner.kind,
                    "owner_id": owner.id,
                    "project_id": project_id,
                    "kind": command.kind.value,
                    "source_hash": provenance.source_hash,
                    "scope_path": provenance.scope.path,
                    "visibility": provenance.visibility,
                    "previous_id": str(command.previous_engram_id)
                    if command.previous_engram_id
                    else None,
                },
            )
            if duplicate:
                raise BrainValidationError(
                    "an active Engram has this provenance; explicit supersession is required"
                )
            if command.previous_engram_id is not None:
                if previous_revision is None:
                    raise BrainValidationError("previous Engram revision conflict")
                updated = await fetch_all_normalized(
                    conn,
                    """UPDATE engrams SET aggregate_revision = %(revision)s, lifecycle = 'superseded',
                       eligibility = 'provisional', active_content_hash = NULL, updated_at = now()
                       WHERE tenant_id = %(tenant_id)s AND engram_id::text = %(engram_id)s
                         AND owner_kind = %(owner_kind)s AND owner_id = %(owner_id)s
                         AND (%(owner_kind)s <> 'user' OR project_id = %(project_id)s)
                         AND aggregate_revision = %(expected_revision)s AND lifecycle = 'active'
                         AND eligibility = 'provisional' RETURNING aggregate_revision""",
                    {
                        "revision": previous_revision + 1,
                        "tenant_id": tenant_id,
                        "engram_id": str(command.previous_engram_id),
                        "owner_kind": owner.kind,
                        "owner_id": owner.id,
                        "project_id": project_id,
                        "expected_revision": previous_revision,
                    },
                )
                if len(updated) != 1:
                    raise BrainValidationError("previous Engram revision conflict")
                if await self._active_content_hash_exists(
                    conn,
                    tenant_id=tenant_id,
                    user_id=owner.owner_user_id,
                    project_id=project_id,
                    content_hash=content_hash,
                    owner=owner,
                ):
                    raise BrainValidationError("an active Engram already has this content hash")
            engram_id = str(uuid4())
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
            confidence = min(command.submitted_confidence, 0.5)
            try:
                _ = await conn.execute(
                    "INSERT INTO engrams (engram_id, tenant_id, owner_kind, owner_id, owner_user_id, project_id, current_revision, lifecycle, eligibility, active_content_hash) VALUES (%s, %s, %s, %s, %s, %s, 1, 'active', 'provisional', %s)",
                    (
                        engram_id,
                        tenant_id,
                        owner.kind,
                        owner.id,
                        owner.owner_user_id,
                        project_id,
                        content_hash,
                    ),
                )
            except UniqueViolation as exc:
                raise BrainValidationError(
                    "an active Engram already has this content hash"
                ) from exc
            _ = await conn.execute(
                "INSERT INTO engram_revisions (engram_id, revision, tenant_id, kind, markdown, content_hash, source_hash, lifecycle, eligibility, submitted_confidence, confidence, cap_policy_version, scope_path, visibility, source_visibility, redaction_status, source_type, reviewer_state, cache_key, cache_scope_mode, cache_scope_path, cache_stability, provenance) VALUES (%s, 1, %s, %s, %s, %s, %s, 'active', 'provisional', %s, %s, %s, %s::ltree, %s, %s, %s, %s, %s, %s, %s, %s::ltree, %s, %s)",
                (
                    engram_id,
                    tenant_id,
                    command.kind.value,
                    command.markdown,
                    content_hash,
                    provenance.source_hash,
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
                    Jsonb([provenance.model_dump(mode="json")]),
                ),
            )
            for cell_id in sorted(command.linked_cell_ids, key=str):
                _ = await conn.execute(
                    "INSERT INTO engram_links (engram_id, revision, tenant_id, cell_id) VALUES (%s, 1, %s, %s)",
                    (engram_id, tenant_id, str(cell_id)),
                )
            for ordinal, reference in enumerate(command.evidence_refs):
                _ = await conn.execute(
                    "INSERT INTO engram_evidence (engram_id, revision, tenant_id, ordinal, reference_json) VALUES (%s, 1, %s, %s, %s)",
                    (engram_id, tenant_id, ordinal, Jsonb(reference.model_dump(mode="json"))),
                )
            await self._persist_engram_dependencies(
                conn,
                tenant_id=tenant_id,
                project_id=project_id,
                engram_id=engram_id,
                revision=1,
                resolved=resolved,
                subject=subject,
            )
            if owner.kind == "user":
                _ = await conn.execute(
                    "INSERT INTO engram_replays (tenant_id, owner_user_id, project_id, operation_id, request_digest, engram_id, revision) VALUES (%s, %s, %s, %s, %s, %s, 1)",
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
                _ = await conn.execute(
                    """INSERT INTO engram_transitions (
                        engram_id, revision, tenant_id, operation_id, request_digest, transition,
                        expected_revision, previous_lifecycle, previous_eligibility, lifecycle,
                        eligibility, successor_engram_id
                    ) VALUES (%(engram_id)s, %(revision)s, %(tenant_id)s, %(operation_id)s,
                              %(request_digest)s, 'supersede', %(expected_revision)s,
                              %(previous_lifecycle)s, %(previous_eligibility)s, 'superseded',
                              'provisional', %(successor_engram_id)s)""",
                    {
                        "engram_id": str(command.previous_engram_id),
                        "revision": revision,
                        "tenant_id": tenant_id,
                        "operation_id": str(command.operation_id),
                        "request_digest": digest,
                        "expected_revision": previous_revision,
                        "previous_lifecycle": previous_lifecycle,
                        "previous_eligibility": previous_eligibility,
                        "successor_engram_id": engram_id,
                    },
                )
            if operation_commit is None:
                await self._record_operation(
                    conn,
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
                await self._authorized_row(
                    conn,
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    project_id=project_id,
                    engram_id=engram_id,
                )
                if owner.kind == "user"
                else await self._authorized_owned_row(conn, owner=owner, engram_id=engram_id)
            )
            if row is None:
                raise BrainValidationError("Engram write did not produce a readable revision")
            record = await self._record(conn, row)
            if operation_commit is not None:
                from .engram_operation_receipts import commit_engram_operation_postgres

                await commit_engram_operation_postgres(
                    conn,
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
        """Commit a Project/Tenant Engram and its operation receipt atomically."""
        return await self.curate_engram(
            subject=subject,
            tenant_id=owner.tenant_id,
            user_id=owner.owner_user_id,
            project_id=owner.project_id,
            command=command,
            owner=owner,
            operation_commit=operation_commit,
        )


__all__ = ("EngramsMixin",)
