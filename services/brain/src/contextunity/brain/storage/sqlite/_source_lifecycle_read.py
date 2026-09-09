"""SQLite immutable source-revision reader."""

from __future__ import annotations

import sqlite3
import uuid
from hashlib import sha256
from typing import Protocol

from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)

from contextunity.brain.core.exceptions import (
    BrainGraphError,
    BrainStorageError,
    StaleSourceRevisionError,
)
from contextunity.brain.graph_enrichment import ImmutableSourceRevisionSnapshot, SnapshotMember

from ._source_lifecycle_common import (
    ManifestRow,
    SourceLifecycleCommonMixin,
    manifest_hash,
    snapshot_optional_str,
    snapshot_ordinal,
    snapshot_redaction_status,
    snapshot_required_str,
    snapshot_visibility,
)


class ImmutableSourceRevisionTransactionObserver(Protocol):
    """Observe the immutable-source reader after its SQLite write lock starts."""

    def transaction_started(self) -> None:
        """Observe the owner transaction after ``BEGIN IMMEDIATE`` succeeds."""


class SourceLifecycleReadMixin(SourceLifecycleCommonMixin):
    """Read active immutable manifests as graph-enrichment snapshots."""

    _immutable_source_revision_transaction_observer: (
        ImmutableSourceRevisionTransactionObserver | None
    ) = None

    def set_immutable_source_revision_transaction_observer_for_testing(
        self, observer: ImmutableSourceRevisionTransactionObserver | None
    ) -> None:
        """Install an opt-in test observer at the immutable snapshot lock boundary."""
        self._immutable_source_revision_transaction_observer = observer

    async def read_immutable_source_revision(
        self, *, tenant_id: str, source_id: uuid.UUID, source_revision_id: uuid.UUID
    ) -> ImmutableSourceRevisionSnapshot:
        """Read the exact active head and its immutable manifest projection."""
        source_key, revision_key = str(source_id), str(source_revision_id)
        conn: sqlite3.Connection | None = None
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            observer = self._immutable_source_revision_transaction_observer
            if observer is not None:
                observer.transaction_started()
            source = cursor.execute(
                """SELECT user_id, visibility, redaction_status, scope_path, state, current_revision_id, owner_source_type
                   FROM cell_sources
                   WHERE tenant_id = ? AND source_id = ?""",
                (tenant_id, source_key),
            ).fetchone()
            if source is None:
                raise BrainGraphError(message="Source snapshot was not found")
            if source["state"] != "active" or source["current_revision_id"] != revision_key:
                raise StaleSourceRevisionError()
            revision = cursor.execute(
                """SELECT manifest_hash, redaction_status FROM cell_source_revisions
                   WHERE tenant_id = ? AND source_id = ? AND revision_id = ?""",
                (tenant_id, source_key, revision_key),
            ).fetchone()
            if revision is None:
                raise BrainGraphError(message="Source revision snapshot was not found")
            rows = cursor.execute(
                """SELECT manifest.ordinal, manifest.record_key, manifest.cell_id,
                   manifest.content_hash, manifest.reference_label, manifest.reference_locator,
                   manifest.reference_anchor, manifest.adapter_detail, cells.tenant_id AS cell_tenant_id,
                   cells.user_id AS cell_user_id, cells.source_id AS cell_source_id,
                   cells.source_revision_id AS cell_source_revision_id,
                   cells.source_record_key AS cell_source_record_key,
                   cells.content_hash AS cell_content_hash, cells.scope_path AS cell_scope_path,
                   cells.visibility AS cell_visibility, cells.source_type AS cell_source_type,
                   cells.cell_kind, cells.title, cells.content
                   FROM cell_source_revision_cells AS manifest
                   LEFT JOIN cells ON cells.tenant_id = manifest.tenant_id AND cells.id = manifest.cell_id
                   WHERE manifest.tenant_id = ? AND manifest.source_id = ? AND manifest.revision_id = ?
                   ORDER BY manifest.ordinal""",
                (tenant_id, source_key, revision_key),
            ).fetchall()
            if not rows:
                raise BrainGraphError(message="Source revision snapshot has no immutable members")
            visibility = snapshot_visibility(source["visibility"])
            redaction_status = snapshot_redaction_status(source["redaction_status"])
            if snapshot_redaction_status(revision["redaction_status"]) != redaction_status:
                raise BrainGraphError(message="Source snapshot redaction status is invalid")
            scope_path = snapshot_required_str(source["scope_path"], field="scope path")
            owner_user_id = snapshot_optional_str(source["user_id"], field="owner")
            cell_visibility = "private" if visibility == "user" else "tenant"
            manifest_rows: list[ManifestRow] = []
            members: list[SnapshotMember] = []
            for row in rows:
                ordinal = snapshot_ordinal(row["ordinal"])
                record_key = snapshot_required_str(row["record_key"], field="record key")
                cell_id = snapshot_required_str(row["cell_id"], field="cell id")
                manifest_content_hash = snapshot_required_str(
                    row["content_hash"], field="manifest content hash"
                )
                adapter_detail = row["adapter_detail"]
                if adapter_detail is not None and not isinstance(adapter_detail, bytes):
                    raise BrainGraphError(
                        message="Source snapshot has invalid manifest adapter detail"
                    )
                if (
                    snapshot_required_str(row["cell_tenant_id"], field="Cell tenant") != tenant_id
                    or snapshot_optional_str(row["cell_user_id"], field="Cell owner")
                    != owner_user_id
                    or snapshot_required_str(row["cell_source_id"], field="Cell source")
                    != source_key
                    or snapshot_required_str(
                        row["cell_source_revision_id"], field="Cell source revision"
                    )
                    != revision_key
                    or snapshot_required_str(row["cell_source_record_key"], field="Cell record key")
                    != record_key
                    or snapshot_required_str(row["cell_content_hash"], field="Cell content hash")
                    != manifest_content_hash
                    or snapshot_required_str(row["cell_scope_path"], field="Cell scope path")
                    != scope_path
                    or snapshot_required_str(row["cell_visibility"], field="Cell visibility")
                    != cell_visibility
                ):
                    raise BrainGraphError(message="Source snapshot Cell provenance is invalid")
                try:
                    manifest_cell_id = uuid.UUID(cell_id)
                except ValueError as exc:
                    raise BrainGraphError(message="Source snapshot has an invalid cell id") from exc
                content = snapshot_required_str(row["content"], field="content")
                cell_source_type = snapshot_required_str(
                    row["cell_source_type"], field="Cell source type"
                )
                if cell_source_type != snapshot_required_str(
                    source["owner_source_type"], field="source owner type"
                ):
                    raise BrainGraphError(message="Source snapshot Cell provenance is invalid")
                if (
                    canonical_braincell_content_hash(
                        identity=BrainCellIdentityInput(source_type=cell_source_type),
                        tenant_id=tenant_id,
                        user_id=owner_user_id,
                        cell_kind=snapshot_required_str(row["cell_kind"], field="Cell kind"),
                        content=content,
                    )
                    != manifest_content_hash
                ):
                    raise BrainGraphError(message="Source snapshot Cell content hash is invalid")
                manifest_rows.append(
                    (
                        ordinal,
                        record_key,
                        cell_id,
                        manifest_content_hash,
                        snapshot_optional_str(row["reference_label"], field="reference label"),
                        snapshot_optional_str(row["reference_locator"], field="reference locator"),
                        snapshot_optional_str(row["reference_anchor"], field="reference anchor"),
                        adapter_detail,
                    )
                )
                members.append(
                    SnapshotMember(
                        ordinal=ordinal,
                        record_key=record_key,
                        content="" if redaction_status == "redacted" else content,
                        content_hash=sha256(
                            ("" if redaction_status == "redacted" else content).encode("utf-8")
                        ).hexdigest(),
                        manifest_cell_id=manifest_cell_id,
                        title=snapshot_optional_str(row["title"], field="title"),
                        reference_label=snapshot_optional_str(
                            row["reference_label"], field="reference label"
                        ),
                        reference_locator=snapshot_optional_str(
                            row["reference_locator"], field="reference locator"
                        ),
                        reference_anchor=snapshot_optional_str(
                            row["reference_anchor"], field="reference anchor"
                        ),
                        scope_path=scope_path,
                        source_visibility=visibility,
                    )
                )
            manifest_digest = snapshot_required_str(
                revision["manifest_hash"], field="manifest hash"
            )
            if manifest_hash(manifest_rows) != manifest_digest:
                raise BrainGraphError(message="Source snapshot manifest hash is invalid")
            snapshot = ImmutableSourceRevisionSnapshot(
                tenant_id=tenant_id,
                source_id=source_id,
                source_revision_id=source_revision_id,
                source_owner_user_id=owner_user_id,
                source_visibility=visibility,
                redaction_status=redaction_status,
                scope_path=scope_path,
                manifest_digest=manifest_digest,
                members=tuple(members),
            )
            conn.commit()
            return snapshot
        except sqlite3.Error as exc:
            raise BrainStorageError("Source snapshot backend is unavailable") from exc
        finally:
            if conn is not None:
                conn.close()
