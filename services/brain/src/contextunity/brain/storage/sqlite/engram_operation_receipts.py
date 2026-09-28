"""SQLite persistence for the durable Router Engram operation receipt."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from contextunity.core.cell_edges import CellRelation
from contextunity.core.engram_operations import (
    EngramOperationReceipt,
    EngramServiceAudience,
    EngramServiceSelection,
    FinishEngramConsolidation,
    RecordEngramOperationAttemptRequest,
)
from contextunity.core.engram_sources import (
    EngramSelectedCell,
    EngramSelectedEdge,
    EngramSourcePinReceipt,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
)
from contextunity.core.engrams import EngramRecord

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ..engram_operation_receipts import (
    MAX_SERVICE_OPERATION_SECONDS,
    SERVICE_OPERATION_KIND,
    actor_audit_for_attempt,
    operation_output_digest,
    owner_values,
    receipt_from_row,
    selection_digest,
    timestamp_text,
)


class SqliteEngramOperationReceiptsMixin:
    """Transactionally reserve, finish, replay, and commit service operations."""

    if TYPE_CHECKING:

        def _get_connection(self, *, load_vector: bool = True) -> sqlite3.Connection: ...

    async def select_engram_sources(
        self, *, request: SelectEngramSourcesRequest, producer_project_id: str
    ) -> SelectEngramSourcesReceipt:
        """Select current, active-grant source cells and edges in a closed time window."""
        audience = request.audience
        audience_id = audience.project_id if audience.kind == "project" else audience.tenant_id
        authority_revision: int | None = None
        with self._get_connection(load_vector=False) as db:
            _ = db.execute("BEGIN IMMEDIATE")
            if audience.kind == "tenant":
                authority = db.execute(
                    "SELECT publisher_project_id, revision, state FROM tenant_engram_authority WHERE tenant_id=?",
                    (audience.tenant_id,),
                ).fetchone()
                if (
                    authority is None
                    or authority["state"] != "active"
                    or authority["publisher_project_id"] != producer_project_id
                ):
                    raise BrainValidationError(
                        "Tenant Engram publisher authority is not active for this service"
                    )
                authority_revision = int(authority["revision"])

            cell_rows = db.execute(
                f"""SELECT grant.grant_id, grant.current_revision AS grant_revision,
                    grant.tenant_authority_revision, source.source_id, revision.revision_id AS source_revision_id,
                    revision.accepted_at, revision.manifest_hash, manifest.record_key,
                    cell.id AS cell_id, cell.content, cell.content_hash
                FROM engram_source_grants AS grant
                JOIN cell_sources AS source ON source.tenant_id=grant.tenant_id
                    AND source.source_id=grant.source_id
                JOIN cell_source_revisions AS revision ON revision.tenant_id=source.tenant_id
                    AND revision.source_id=source.source_id AND revision.revision_id=source.current_revision_id
                JOIN cell_source_revision_cells AS manifest ON manifest.tenant_id=revision.tenant_id
                    AND manifest.source_id=revision.source_id AND manifest.revision_id=revision.revision_id
                JOIN cells AS cell ON cell.tenant_id=manifest.tenant_id AND cell.id=manifest.cell_id
                    AND cell.source_id=manifest.source_id AND cell.source_revision_id=manifest.revision_id
                    AND cell.source_record_key=manifest.record_key AND cell.content_hash=manifest.content_hash
                WHERE grant.tenant_id=? AND grant.audience_kind=? AND grant.audience_id=?
                    AND grant.source_kind='cell_source' AND grant.state='active'
                    AND (? IS NULL OR grant.tenant_authority_revision=?)
                    AND source.state='active' AND source.visibility='tenant' AND source.user_id IS NULL
                    AND cell.visibility='tenant' AND cell.user_id IS NULL
                    AND source.current_revision_id=grant.source_revision_id
                    AND revision.result_state='active' AND julianday(revision.accepted_at)>=julianday(?)
                    AND julianday(revision.accepted_at)<julianday(?)
                    AND {CELL_CURRENTNESS_SQL.replace("cells.", "cell.")}
                ORDER BY revision.accepted_at, source.source_id, manifest.record_key, cell.id
                LIMIT ?""",
                (
                    audience.tenant_id,
                    audience.kind,
                    audience_id,
                    authority_revision,
                    authority_revision,
                    timestamp_text(request.accepted_at_start),
                    timestamp_text(request.accepted_at_end),
                    request.max_source_refs,
                ),
            ).fetchall()
            cells = tuple(
                EngramSelectedCell(
                    source_id=str(row["source_id"]),
                    source_revision_id=str(row["source_revision_id"]),
                    accepted_at=_as_utc_datetime(row["accepted_at"]),
                    manifest_hash=str(row["manifest_hash"]),
                    grant_id=str(row["grant_id"]),
                    grant_revision=int(row["grant_revision"]),
                    tenant_authority_revision=(
                        int(row["tenant_authority_revision"])
                        if row["tenant_authority_revision"] is not None
                        else None
                    ),
                    cell_id=str(row["cell_id"]),
                    record_key=str(row["record_key"]),
                    content=str(row["content"]),
                    content_hash=str(row["content_hash"]),
                )
                for row in cell_rows
            )
            selected_cells = {cell.cell_id: cell for cell in cells}
            remaining_refs = request.max_source_refs - len(cells)
            edge_rows = (
                db.execute(
                    """SELECT grant.grant_id, grant.current_revision AS grant_revision,
                    grant.tenant_authority_revision, revision.edge_id, revision.revision_id,
                    revision.created_at, revision.content_hash, revision.source_cell_id,
                    revision.target_cell_id, revision.relation, revision.weight
                FROM engram_source_grants AS grant
                JOIN cell_edges AS edge ON edge.tenant_id=grant.tenant_id AND edge.edge_id=grant.source_id
                JOIN cell_edge_revisions AS revision ON revision.tenant_id=edge.tenant_id
                    AND revision.edge_id=edge.edge_id AND revision.revision_id=edge.current_revision_id
                JOIN cells AS source_cell ON source_cell.tenant_id=revision.tenant_id
                    AND source_cell.id=revision.source_cell_id
                JOIN cells AS target_cell ON target_cell.tenant_id=revision.tenant_id
                    AND target_cell.id=revision.target_cell_id
                JOIN cell_sources AS source_cell_source ON source_cell_source.tenant_id=source_cell.tenant_id
                    AND source_cell_source.source_id=source_cell.source_id
                JOIN cell_sources AS target_cell_source ON target_cell_source.tenant_id=target_cell.tenant_id
                    AND target_cell_source.source_id=target_cell.source_id
                WHERE grant.tenant_id=? AND grant.audience_kind=? AND grant.audience_id=?
                    AND grant.source_kind='cell_edge_revision' AND grant.state='active'
                    AND (? IS NULL OR grant.tenant_authority_revision=?)
                    AND edge.current_revision_id=grant.source_revision_id
                    AND source_cell.visibility='tenant' AND source_cell.user_id IS NULL
                    AND target_cell.visibility='tenant' AND target_cell.user_id IS NULL
                    AND source_cell_source.visibility='tenant' AND source_cell_source.user_id IS NULL
                    AND target_cell_source.visibility='tenant' AND target_cell_source.user_id IS NULL
                    AND julianday(revision.created_at)>=julianday(?) AND julianday(revision.created_at)<julianday(?)
                    AND ("""
                    + CELL_CURRENTNESS_SQL.replace("cells.", "source_cell.")
                    + ")"
                    " AND (" + CELL_CURRENTNESS_SQL.replace("cells.", "target_cell.") + ")"
                    " ORDER BY revision.created_at, revision.edge_id, revision.revision_id LIMIT ?",
                    (
                        audience.tenant_id,
                        audience.kind,
                        audience_id,
                        authority_revision,
                        authority_revision,
                        timestamp_text(request.accepted_at_start),
                        timestamp_text(request.accepted_at_end),
                        remaining_refs,
                    ),
                ).fetchall()
                if remaining_refs > 0
                else []
            )
            edges_list: list[EngramSelectedEdge] = []
            for row in edge_rows:
                source_cell_id = str(row["source_cell_id"])
                target_cell_id = str(row["target_cell_id"])
                source_cell = selected_cells.get(source_cell_id)
                target_cell = selected_cells.get(target_cell_id)
                if source_cell is None or target_cell is None:
                    continue
                edges_list.append(
                    EngramSelectedEdge(
                        edge_id=str(row["edge_id"]),
                        revision_id=str(row["revision_id"]),
                        created_at=_as_utc_datetime(row["created_at"]),
                        content_hash=str(row["content_hash"]),
                        source_cell_id=source_cell_id,
                        target_cell_id=target_cell_id,
                        relation=CellRelation(str(row["relation"])),
                        weight=float(row["weight"]),
                        grant_id=str(row["grant_id"]),
                        grant_revision=int(row["grant_revision"]),
                        tenant_authority_revision=(
                            int(row["tenant_authority_revision"])
                            if row["tenant_authority_revision"] is not None
                            else None
                        ),
                        endpoint_pins=(
                            _selected_cell_pin(source_cell, endpoint_role="source"),
                            _selected_cell_pin(target_cell, endpoint_role="target"),
                        ),
                    )
                )
            return SelectEngramSourcesReceipt(
                audience=audience,
                accepted_at_start=request.accepted_at_start,
                accepted_at_end=request.accepted_at_end,
                tenant_authority_revision=authority_revision,
                cells=cells,
                edges=tuple(edges_list),
            )

    async def record_engram_operation_attempt(
        self, *, owner: EngramOwner, request: RecordEngramOperationAttemptRequest
    ) -> EngramOperationReceipt:
        """Persist or replay one exact selected-source attempt."""
        request_owner = EngramOwner.from_audience(
            request.audience, producer_project_id=owner.project_id
        )
        if request_owner != owner:
            raise BrainValidationError("Engram operation audience does not match its owner")
        digest = selection_digest(request.selection)
        now = datetime.now(timezone.utc)
        now_text = timestamp_text(now)
        key = owner_values(owner, request.operation_id)
        with self._get_connection(load_vector=False) as db:
            _ = db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? AND owner_id=? "
                "AND operation_id=? AND operation_kind=?",
                (*key, SERVICE_OPERATION_KIND),
            ).fetchone()
            if row is not None:
                if (
                    row["request_digest"] != request.input_digest
                    or row["selection_digest"] != digest
                ):
                    raise BrainValidationError(
                        "Engram operation id is already bound to a different input or source selection"
                    )
                if row["status"] != "running":
                    db.commit()
                    return receipt_from_row(row, audience=request.audience)
                last_attempt = datetime.fromisoformat(
                    str(row["last_attempt_at"]).replace("Z", "+00:00")
                )
                if last_attempt.tzinfo is None:
                    last_attempt = last_attempt.replace(tzinfo=timezone.utc)
                if last_attempt + timedelta(seconds=MAX_SERVICE_OPERATION_SECONDS) <= now:
                    _ = db.execute(
                        "UPDATE engram_operations SET status='interrupted', last_attempt_at=? WHERE tenant_id=? "
                        "AND owner_kind=? AND owner_id=? AND operation_id=? AND status='running'",
                        (now_text, *key),
                    )
                    interrupted = db.execute(
                        "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? "
                        "AND owner_id=? AND operation_id=? AND operation_kind=?",
                        (*key, SERVICE_OPERATION_KIND),
                    ).fetchone()
                    db.commit()
                    if interrupted is None:
                        raise BrainValidationError("Engram operation receipt disappeared")
                    return receipt_from_row(interrupted, audience=request.audience)
                db.commit()
                return receipt_from_row(row, audience=request.audience)

            actor = actor_audit_for_attempt(request.audience, request.initiator_user_id)
            _ = db.execute(
                """INSERT INTO engram_operations (
                    tenant_id, owner_kind, owner_id, owner_user_id, producer_project_id,
                    operation_id, operation_kind, request_digest, input_digest_version,
                    selection_digest, actor_audit_kind, actor_audit_id, attempt_count,
                    first_attempt_at, last_attempt_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, 'running')""",
                (
                    owner.tenant_id,
                    owner.kind,
                    owner.id,
                    owner.owner_user_id,
                    owner.project_id,
                    str(request.operation_id),
                    SERVICE_OPERATION_KIND,
                    request.input_digest,
                    request.input_digest_version,
                    digest,
                    actor.kind,
                    actor.id,
                    now_text,
                    now_text,
                ),
            )
            row = db.execute(
                "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? "
                "AND owner_id=? AND operation_id=? AND operation_kind=?",
                (*key, SERVICE_OPERATION_KIND),
            ).fetchone()
            db.commit()
        if row is None:
            raise BrainValidationError("Engram operation receipt was not persisted")
        return receipt_from_row(row, audience=request.audience)

    async def get_engram_operation_receipt(
        self,
        *,
        owner: EngramOwner,
        operation_id: UUID,
        audience: EngramServiceAudience,
        expected_input_digest: str | None = None,
        expected_selection: SelectEngramSourcesReceipt | None = None,
    ) -> EngramOperationReceipt | None:
        """Read one service receipt only within its full typed owner key."""
        if audience.kind == "user":
            raise BrainValidationError(
                "service operation receipts accept only Project or Tenant audiences"
            )
        if EngramOwner.from_audience(audience, producer_project_id=owner.project_id) != owner:
            raise BrainValidationError("Engram operation audience does not match its owner")
        if (expected_input_digest is None) != (expected_selection is None):
            raise BrainValidationError(
                "Engram operation replay check requires both input and source selection"
            )
        if expected_selection is not None and expected_selection.audience != audience:
            raise BrainValidationError(
                "Engram operation replay selection does not match its audience"
            )
        key = owner_values(owner, operation_id)
        now = datetime.now(timezone.utc)
        stale_before = timestamp_text(now - timedelta(seconds=MAX_SERVICE_OPERATION_SECONDS))
        with self._get_connection(load_vector=False) as db:
            _ = db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? AND owner_id=? "
                "AND operation_id=? AND operation_kind=?",
                (*key, SERVICE_OPERATION_KIND),
            ).fetchone()
            if row is not None and expected_input_digest is not None:
                expected_digest = (
                    selection_digest(expected_selection) if expected_selection is not None else None
                )
                if (
                    row["request_digest"] != expected_input_digest
                    or row["input_digest_version"] != 2
                    or row["selection_digest"] != expected_digest
                    or row["producer_project_id"] != owner.project_id
                ):
                    raise BrainValidationError(
                        "Engram operation id is already bound to another request"
                    )
            if (
                row is not None
                and row["status"] == "running"
                and row["last_attempt_at"] <= stale_before
            ):
                _ = db.execute(
                    """UPDATE engram_operations SET status='interrupted', last_attempt_at=? WHERE tenant_id=?
                    AND owner_kind=? AND owner_id=? AND operation_id=? AND operation_kind=?
                    AND status='running' AND last_attempt_at <= ?""",
                    (timestamp_text(now), *key, SERVICE_OPERATION_KIND, stale_before),
                )
                row = db.execute(
                    "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? AND owner_id=? "
                    "AND operation_id=? AND operation_kind=?",
                    (*key, SERVICE_OPERATION_KIND),
                ).fetchone()
            db.commit()
        if row is None:
            return None
        return receipt_from_row(row, audience=audience)

    async def finish_engram_operation(
        self, *, owner: EngramOwner, request: FinishEngramConsolidation
    ) -> EngramOperationReceipt:
        """Persist one non-committing terminal outcome with exact snapshot CAS."""
        request_owner = EngramOwner.from_audience(
            request.audience, producer_project_id=owner.project_id
        )
        if request_owner != owner:
            raise BrainValidationError("Engram operation audience does not match its owner")
        key = owner_values(owner, request.operation_id)
        digest = selection_digest(request.selection)
        now_text = timestamp_text(datetime.now(timezone.utc))
        with self._get_connection(load_vector=False) as db:
            _ = db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? AND owner_id=? "
                "AND operation_id=? AND operation_kind=?",
                (*key, SERVICE_OPERATION_KIND),
            ).fetchone()
            if row is None:
                raise BrainValidationError(
                    "Engram operation attempt must be recorded before finalization"
                )
            if row["request_digest"] != request.input_digest or row["selection_digest"] != digest:
                raise BrainValidationError(
                    "Engram operation finalization does not match its running attempt"
                )
            if row["status"] != "running":
                db.commit()
                return receipt_from_row(row, audience=request.audience)
            result = db.execute(
                """UPDATE engram_operations SET status=?, failure_code=?, last_attempt_at=?
                WHERE tenant_id=? AND owner_kind=? AND owner_id=? AND operation_id=?
                    AND operation_kind=? AND status='running' AND request_digest=? AND selection_digest=?""",
                (
                    request.status,
                    request.failure_code,
                    now_text,
                    *key,
                    SERVICE_OPERATION_KIND,
                    request.input_digest,
                    digest,
                ),
            )
            if result.rowcount != 1:
                raise BrainValidationError(
                    "Engram operation terminal receipt compare-and-swap failed"
                )
            row = db.execute(
                "SELECT * FROM engram_operations WHERE tenant_id=? AND owner_kind=? AND owner_id=? "
                "AND operation_id=? AND operation_kind=?",
                (*key, SERVICE_OPERATION_KIND),
            ).fetchone()
            db.commit()
        if row is None:
            raise BrainValidationError("Engram operation receipt disappeared after finalization")
        return receipt_from_row(row, audience=request.audience)


def commit_engram_operation_sqlite(
    db: sqlite3.Connection,
    *,
    owner: EngramOwner,
    operation_commit: EngramOperationCommit,
    record: EngramRecord,
) -> None:
    """Commit a running receipt in the canonical Engram write transaction."""
    operation_commit.validate_owner(owner)
    digest = selection_digest(operation_commit.selection)
    _recheck_grants_sqlite(db, owner=owner, selection=operation_commit.selection)
    result = db.execute(
        """UPDATE engram_operations SET status='committed', failure_code=NULL,
            engram_id=?, outcome_revision=?, output_digest=?, last_attempt_at=?
        WHERE tenant_id=? AND owner_kind=? AND owner_id=? AND operation_id=?
            AND operation_kind=? AND status='running' AND input_digest_version=?
            AND request_digest=? AND selection_digest=? AND producer_project_id=? AND last_attempt_at>?""",
        (
            str(record.engram_id),
            record.revision,
            operation_output_digest(record),
            timestamp_text(datetime.now(timezone.utc)),
            owner.tenant_id,
            owner.kind,
            owner.id,
            str(operation_commit.operation_id),
            SERVICE_OPERATION_KIND,
            operation_commit.input_digest_version,
            operation_commit.input_digest,
            digest,
            owner.project_id,
            timestamp_text(
                datetime.now(timezone.utc) - timedelta(seconds=MAX_SERVICE_OPERATION_SECONDS)
            ),
        ),
    )
    if result.rowcount != 1:
        raise BrainValidationError("Engram operation commit receipt compare-and-swap failed")


def load_committed_engram_operation_sqlite(
    db: sqlite3.Connection,
    *,
    owner: EngramOwner,
    operation_commit: EngramOperationCommit,
) -> tuple[str, int, str] | None:
    """Validate an exact receipt replay and return its committed canonical identity."""
    operation_commit.validate_owner(owner)
    if not isinstance(operation_commit.selection, SelectEngramSourcesReceipt):
        raise BrainValidationError("service receipts accept only Project or Tenant selections")
    row = db.execute(
        """SELECT producer_project_id, request_digest, input_digest_version, selection_digest,
            status, last_attempt_at, engram_id, outcome_revision, output_digest
        FROM engram_operations WHERE tenant_id=? AND owner_kind=? AND owner_id=?
            AND operation_id=? AND operation_kind=?""",
        (*owner_values(owner, operation_commit.operation_id), SERVICE_OPERATION_KIND),
    ).fetchone()
    if (
        row is None
        or row["producer_project_id"] != owner.project_id
        or row["request_digest"] != operation_commit.input_digest
        or row["input_digest_version"] != operation_commit.input_digest_version
        or row["selection_digest"] != selection_digest(operation_commit.selection)
    ):
        raise BrainValidationError("Engram operation commit does not match its reserved receipt")
    if row["status"] == "running":
        last_attempt = _as_utc_datetime(row["last_attempt_at"])
        if last_attempt + timedelta(seconds=MAX_SERVICE_OPERATION_SECONDS) <= datetime.now(
            timezone.utc
        ):
            raise BrainValidationError("Engram operation attempt expired before canonical commit")
        return None
    if row["status"] != "committed":
        raise BrainValidationError("Engram operation already has a non-commit terminal result")
    engram_id = row["engram_id"]
    revision = row["outcome_revision"]
    output_digest = row["output_digest"]
    if (
        not isinstance(engram_id, str)
        or isinstance(revision, bool)
        or not isinstance(revision, int)
        or not isinstance(output_digest, str)
    ):
        raise BrainValidationError("Committed Engram operation receipt has invalid result fields")
    return engram_id, revision, output_digest


def _recheck_grants_sqlite(
    db: sqlite3.Connection, *, owner: EngramOwner, selection: EngramServiceSelection
) -> None:
    """Recheck every selected Project/Tenant grant and tenant publisher in-transaction."""
    audience = selection.audience
    if not isinstance(selection, SelectEngramSourcesReceipt):
        raise BrainValidationError("service receipts accept only Project or Tenant selections")
    entries: list[tuple[str, str, str, str, int, int | None]] = []
    for cell in selection.cells:
        entries.append(
            (
                "cell_source",
                cell.source_id,
                cell.source_revision_id,
                cell.grant_id,
                cell.grant_revision,
                cell.tenant_authority_revision,
            )
        )
    for edge in getattr(selection, "edges", ()):
        entries.append(
            (
                "cell_edge_revision",
                edge.edge_id,
                edge.revision_id,
                edge.grant_id,
                edge.grant_revision,
                edge.tenant_authority_revision,
            )
        )
    for source_kind, source_id, revision_id, grant_id, revision, authority_revision in entries:
        grant = db.execute(
            """SELECT state, grant_id, current_revision, tenant_authority_revision,
                source_hash, source_pins_json
            FROM engram_source_grants WHERE tenant_id=? AND audience_kind=? AND audience_id=?
                AND source_kind=? AND source_id=? AND source_revision_id=?""",
            (
                owner.tenant_id,
                audience.kind,
                audience.project_id if audience.kind == "project" else audience.tenant_id,
                source_kind,
                source_id,
                revision_id,
            ),
        ).fetchone()
        if (
            grant is None
            or grant["state"] != "active"
            or grant["grant_id"] != grant_id
            or grant["current_revision"] != revision
            or grant["tenant_authority_revision"] != authority_revision
        ):
            raise BrainValidationError("Selected Engram source grant is stale or revoked")
        current_hash, current_pins = _current_source_pins_sqlite(
            db,
            tenant_id=owner.tenant_id,
            source_kind=source_kind,
            source_id=source_id,
            source_revision_id=revision_id,
        )
        stored_pins_value = grant["source_pins_json"]
        try:
            stored_pins = (
                json.loads(stored_pins_value)
                if isinstance(stored_pins_value, str)
                else stored_pins_value
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("Selected Engram source grant pins are malformed") from exc
        if stored_pins != current_pins or grant["source_hash"] != current_hash:
            raise BrainValidationError(
                "Selected Engram source grant no longer matches current pins"
            )
    for cell in getattr(selection, "cells", ()):
        current = db.execute(
            """SELECT cell.content, cell.content_hash, cell.source_record_key,
                revision.accepted_at, revision.manifest_hash
            FROM cells AS cell
            JOIN cell_sources AS source ON source.tenant_id=cell.tenant_id AND source.source_id=cell.source_id
            JOIN cell_source_revisions AS revision ON revision.tenant_id=source.tenant_id
                AND revision.source_id=source.source_id AND revision.revision_id=source.current_revision_id
            JOIN cell_source_revision_cells AS manifest ON manifest.tenant_id=cell.tenant_id
                AND manifest.source_id=cell.source_id AND manifest.revision_id=cell.source_revision_id
                AND manifest.cell_id=cell.id AND manifest.record_key=cell.source_record_key
                AND manifest.content_hash=cell.content_hash
            WHERE cell.tenant_id=? AND cell.id=? AND cell.source_id=? AND cell.source_revision_id=?
                AND source.state='active' AND source.visibility='tenant' AND source.user_id IS NULL
                AND cell.visibility='tenant' AND cell.user_id IS NULL
                AND source.current_revision_id=cell.source_revision_id
                AND """
            + CELL_CURRENTNESS_SQL.replace("cells.", "cell."),
            (owner.tenant_id, cell.cell_id, cell.source_id, cell.source_revision_id),
        ).fetchone()
        if (
            current is None
            or current["content"] != cell.content
            or current["content_hash"] != cell.content_hash
            or current["source_record_key"] != cell.record_key
            or current["manifest_hash"] != cell.manifest_hash
            or _as_utc_datetime(current["accepted_at"]) != cell.accepted_at
        ):
            raise BrainValidationError("Selected BrainCell source snapshot is stale")
    for edge in selection.edges:
        current = db.execute(
            """SELECT revision.created_at, revision.content_hash, revision.source_cell_id,
                revision.target_cell_id, revision.relation, revision.weight
            FROM cell_edges AS edge
            JOIN cell_edge_revisions AS revision ON revision.tenant_id=edge.tenant_id
                AND revision.edge_id=edge.edge_id AND revision.revision_id=edge.current_revision_id
            WHERE edge.tenant_id=? AND edge.edge_id=? AND edge.current_revision_id=?""",
            (owner.tenant_id, edge.edge_id, edge.revision_id),
        ).fetchone()
        if (
            current is None
            or current["content_hash"] != edge.content_hash
            or current["source_cell_id"] != edge.source_cell_id
            or current["target_cell_id"] != edge.target_cell_id
            or current["relation"] != edge.relation.value
            or float(current["weight"]) != edge.weight
            or _as_utc_datetime(current["created_at"]) != edge.created_at
        ):
            raise BrainValidationError("Selected CellEdge revision is stale")
        current_pins = (
            _current_cell_pin_sqlite(
                db, tenant_id=owner.tenant_id, cell_id=edge.source_cell_id, endpoint_role="source"
            ),
            _current_cell_pin_sqlite(
                db, tenant_id=owner.tenant_id, cell_id=edge.target_cell_id, endpoint_role="target"
            ),
        )
        selected_pins = tuple(pin.model_dump(mode="json") for pin in edge.endpoint_pins)
        if tuple(current_pins) != selected_pins:
            raise BrainValidationError("Selected CellEdge endpoint snapshot is stale")
    if audience.kind == "tenant":
        authority = db.execute(
            "SELECT revision, state, publisher_project_id FROM tenant_engram_authority WHERE tenant_id=?",
            (owner.tenant_id,),
        ).fetchone()
        if (
            authority is None
            or authority["state"] != "active"
            or authority["revision"] != selection.tenant_authority_revision
            or authority["publisher_project_id"] != owner.project_id
        ):
            raise BrainValidationError("Tenant Engram authority changed after source selection")


def _as_utc_datetime(value: object) -> datetime:
    """Decode one database timestamp for strict source selection models."""
    from ..engram_operation_receipts import parse_datetime

    return parse_datetime(value)


def _selected_cell_pin(
    cell: EngramSelectedCell, *, endpoint_role: Literal["source", "target"]
) -> EngramSourcePinReceipt:
    """Bind one selected edge endpoint to its exact current CellSource pin."""
    return EngramSourcePinReceipt(
        endpoint_role=endpoint_role,
        source_id=cell.source_id,
        source_revision_id=cell.source_revision_id,
        record_key=cell.record_key,
        cell_id=cell.cell_id,
        content_hash=cell.content_hash,
        manifest_hash=cell.manifest_hash,
    )


def _current_source_pins_sqlite(
    db: sqlite3.Connection,
    *,
    tenant_id: str,
    source_kind: str,
    source_id: str,
    source_revision_id: str,
) -> tuple[str, list[dict[str, object]]]:
    """Recompute the grant digest only from its current source and endpoint pins."""
    pins: list[dict[str, object]]
    if source_kind == "cell_source":
        rows = db.execute(
            """SELECT manifest.record_key, manifest.cell_id, manifest.content_hash, revision.manifest_hash
            FROM cell_sources AS source
            JOIN cell_source_revisions AS revision ON revision.tenant_id=source.tenant_id
                AND revision.source_id=source.source_id AND revision.revision_id=source.current_revision_id
            JOIN cell_source_revision_cells AS manifest ON manifest.tenant_id=source.tenant_id
                AND manifest.source_id=source.source_id AND manifest.revision_id=revision.revision_id
            JOIN cells AS cell ON cell.tenant_id=manifest.tenant_id AND cell.id=manifest.cell_id
                AND cell.source_id=manifest.source_id AND cell.source_revision_id=manifest.revision_id
                AND cell.source_record_key=manifest.record_key AND cell.content_hash=manifest.content_hash
            WHERE source.tenant_id=? AND source.source_id=? AND source.current_revision_id=?
                AND source.state='active' AND source.visibility='tenant' AND source.user_id IS NULL
                AND cell.visibility='tenant' AND cell.user_id IS NULL
                AND """
            + CELL_CURRENTNESS_SQL.replace("cells.", "cell.")
            + " ORDER BY manifest.record_key",
            (tenant_id, source_id, source_revision_id),
        ).fetchall()
        if not rows:
            raise BrainValidationError("Selected CellSource revision is no longer current")
        pins = [
            {
                "endpoint_role": None,
                "source_id": source_id,
                "source_revision_id": source_revision_id,
                "record_key": str(row["record_key"]),
                "cell_id": str(row["cell_id"]),
                "content_hash": str(row["content_hash"]),
                "manifest_hash": str(row["manifest_hash"]),
            }
            for row in rows
        ]
    else:
        edge = db.execute(
            """SELECT source_cell_id, target_cell_id FROM cell_edge_revisions
            WHERE tenant_id=? AND edge_id=? AND revision_id=?
                AND EXISTS (SELECT 1 FROM cell_edges WHERE tenant_id=? AND edge_id=? AND current_revision_id=?)""",
            (tenant_id, source_id, source_revision_id, tenant_id, source_id, source_revision_id),
        ).fetchone()
        if edge is None:
            raise BrainValidationError("Selected CellEdge revision is no longer current")
        pins = [
            _current_cell_pin_sqlite(
                db,
                tenant_id=tenant_id,
                cell_id=str(edge["source_cell_id"]),
                endpoint_role="source",
            ),
            _current_cell_pin_sqlite(
                db,
                tenant_id=tenant_id,
                cell_id=str(edge["target_cell_id"]),
                endpoint_role="target",
            ),
        ]
    encoded = json.dumps(pins, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), pins


def _current_cell_pin_sqlite(
    db: sqlite3.Connection,
    *,
    tenant_id: str,
    cell_id: str,
    endpoint_role: Literal["source", "target"],
) -> dict[str, object]:
    """Resolve one exact current CellSource pin for selected edge endpoints."""
    row = db.execute(
        """SELECT cell.source_id, cell.source_revision_id, cell.source_record_key, cell.id,
            cell.content_hash, revision.manifest_hash
        FROM cells AS cell JOIN cell_sources AS source ON source.tenant_id=cell.tenant_id
            AND source.source_id=cell.source_id
        JOIN cell_source_revisions AS revision ON revision.tenant_id=source.tenant_id
            AND revision.source_id=source.source_id AND revision.revision_id=source.current_revision_id
        WHERE cell.tenant_id=? AND cell.id=? AND cell.source_revision_id=source.current_revision_id
            AND source.state='active' AND source.visibility='tenant' AND source.user_id IS NULL
            AND cell.visibility='tenant' AND cell.user_id IS NULL AND """
        + CELL_CURRENTNESS_SQL.replace("cells.", "cell."),
        (tenant_id, cell_id),
    ).fetchone()
    if row is None:
        raise BrainValidationError("Selected CellEdge endpoint is no longer current")
    return {
        "endpoint_role": endpoint_role,
        "source_id": str(row["source_id"]),
        "source_revision_id": str(row["source_revision_id"]),
        "record_key": str(row["source_record_key"]),
        "cell_id": str(row["id"]),
        "content_hash": str(row["content_hash"]),
        "manifest_hash": str(row["manifest_hash"]),
    }


__all__ = [
    "SqliteEngramOperationReceiptsMixin",
    "commit_engram_operation_sqlite",
    "load_committed_engram_operation_sqlite",
]
