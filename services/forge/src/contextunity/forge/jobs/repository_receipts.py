"""Append-only document lifecycle receipt persistence."""

from __future__ import annotations

import json
import math
import sqlite3
import time

from contextunity.core.types import is_json_dict

from .contracts import (
    WORKSPACE_PURGE_KIND,
    ClaimedJob,
    DocumentLifecycleOperation,
    DocumentLifecycleOutcome,
    DocumentLifecycleReceipt,
    DocumentLifecycleReceiptInput,
    DocumentLifecycleState,
    WorkspacePurgeAuthority,
)
from .errors import (
    ForgeJobCapacityError,
    ForgeJobConflictError,
    ForgeJobHandlerError,
    ForgeJobInvalidArgumentError,
)
from .repository_contract import validate_text
from .repository_purge_inventory import (
    MAX_PURGE_RECEIPTS,
    is_canonical_uuid,
    validate_workspace_purge_instance_token,
    validate_workspace_purge_plan,
)
from .repository_storage import RepositoryStorageMixin


def _validate_receipt_input(receipt: DocumentLifecycleReceiptInput) -> None:
    validate_text(receipt["document_key"], label="document key", maximum=1024)
    if (
        len(receipt["input_revision"]) != 64
        or receipt["input_revision"].lower() != receipt["input_revision"]
    ):
        raise ForgeJobInvalidArgumentError("Invalid document input revision")
    if not all(
        is_canonical_uuid(receipt[field])
        for field in ("operation_id", "source_id", "revision_id")
    ) or any(
        receipt[field] is not None and not is_canonical_uuid(receipt[field])
        for field in ("expected_revision_id", "previous_revision_id")
    ):
        raise ForgeJobInvalidArgumentError("Invalid document lifecycle receipt UUID")


def _receipt_from_row(row: sqlite3.Row) -> DocumentLifecycleReceipt:
    operation_value = str(row["operation"])
    outcome_value = str(row["outcome"])
    state_value = str(row["state"])
    operations: dict[str, DocumentLifecycleOperation] = {
        "create": "create",
        "replace": "replace",
        "reactivate": "reactivate",
        "delete": "delete",
    }
    outcomes: dict[str, DocumentLifecycleOutcome] = {
        "created": "created",
        "replaced": "replaced",
        "reactivated": "reactivated",
        "deleted": "deleted",
    }
    states: dict[str, DocumentLifecycleState] = {"active": "active", "deleted": "deleted"}
    try:
        operation = operations[operation_value]
        outcome = outcomes[outcome_value]
        state = states[state_value]
    except KeyError as error:
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid") from error
    text_fields = (
        "operation_id",
        "workspace_id",
        "job_id",
        "document_key",
        "input_revision",
        "source_id",
        "revision_id",
    )
    nullable_text_fields = ("expected_revision_id", "previous_revision_id")
    if (
        any(not isinstance(row[field], str) for field in text_fields)
        or any(
            row[field] is not None and not isinstance(row[field], str)
            for field in nullable_text_fields
        )
        or not isinstance(row["receipt_sequence"], int)
        or isinstance(row["receipt_sequence"], bool)
        or int(row["receipt_sequence"]) < 1
        or not isinstance(row["accepted_at"], int | float)
        or isinstance(row["accepted_at"], bool)
        or not math.isfinite(float(row["accepted_at"]))
    ):
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid")
    receipt: DocumentLifecycleReceipt = {
        "operation_id": str(row["operation_id"]),
        "workspace_id": str(row["workspace_id"]),
        "job_id": str(row["job_id"]),
        "document_key": str(row["document_key"]),
        "input_revision": str(row["input_revision"]),
        "expected_revision_id": str(row["expected_revision_id"])
        if row["expected_revision_id"] is not None
        else None,
        "source_id": str(row["source_id"]),
        "revision_id": str(row["revision_id"]),
        "previous_revision_id": str(row["previous_revision_id"])
        if row["previous_revision_id"] is not None
        else None,
        "operation": operation,
        "outcome": outcome,
        "state": state,
        "receipt_sequence": int(row["receipt_sequence"]),
        "accepted_at": float(row["accepted_at"]),
    }
    try:
        _validate_receipt_input(_receipt_input_from_receipt(receipt))
        validate_text(receipt["workspace_id"], label="workspace ID", maximum=64)
        is_canonical_uuid(receipt["job_id"])
    except (ForgeJobInvalidArgumentError, ValueError) as error:
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid") from error
    if not is_canonical_uuid(receipt["job_id"]):
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid")
    if (operation, outcome, state) not in {
        ("create", "created", "active"),
        ("replace", "replaced", "active"),
        ("reactivate", "reactivated", "active"),
        ("delete", "deleted", "deleted"),
    }:
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid")
    return receipt


def _receipt_input_from_receipt(
    receipt: DocumentLifecycleReceipt,
) -> DocumentLifecycleReceiptInput:
    return {
        "operation_id": receipt["operation_id"],
        "document_key": receipt["document_key"],
        "input_revision": receipt["input_revision"],
        "expected_revision_id": receipt["expected_revision_id"],
        "source_id": receipt["source_id"],
        "revision_id": receipt["revision_id"],
        "previous_revision_id": receipt["previous_revision_id"],
        "operation": receipt["operation"],
        "outcome": receipt["outcome"],
        "state": receipt["state"],
    }


def _workspace_purge_authority_from_row(
    row: sqlite3.Row | None, *, workspace_id: str
) -> WorkspacePurgeAuthority | None:
    if row is None or not isinstance(row["plan_digest"], str):
        return None
    try:
        payload = json.loads(str(row["payload_json"]))
    except (TypeError, json.JSONDecodeError):
        return None
    if not is_json_dict(payload):
        return None
    instance_token = payload.get("instance_token")
    if not isinstance(instance_token, str):
        return None
    try:
        instance_token = validate_workspace_purge_instance_token(instance_token)
        inventory_digest, plan = validate_workspace_purge_plan(
            payload, workspace_id=workspace_id, instance_token=instance_token
        )
    except (ForgeJobHandlerError, ForgeJobInvalidArgumentError):
        return None
    tombstone = payload.get("tombstone")
    if (
        inventory_digest != row["plan_digest"]
        or not isinstance(tombstone, str)
        or any(
            not isinstance(row[field], int) or isinstance(row[field], bool)
            for field in ("items_total", "items_completed", "items_failed")
        )
        or (int(row["items_total"]), int(row["items_completed"]), int(row["items_failed"]))
        != (len(plan), len(plan), 0)
    ):
        return None
    return {
        "job_id": str(row["job_id"]),
        "inventory_digest": inventory_digest,
        "tombstone": tombstone,
    }


def workspace_purge_fence(connection: sqlite3.Connection, workspace_id: str) -> bool:
    """Keep active and terminal purge authority exclusive until database cleanup."""
    rows = connection.execute(
        "SELECT state,job_id,plan_digest,payload_json,items_total,items_completed,items_failed "
        "FROM forge_jobs WHERE workspace_id=? AND kind=? AND "
        "(state IN ('queued','running') OR (resource_key='workspace-purge' "
        "AND state='succeeded' AND result_code='workspace_purged'))",
        (workspace_id, WORKSPACE_PURGE_KIND),
    ).fetchall()
    return bool(rows)


class RepositoryReceiptsMixin(RepositoryStorageMixin):
    """Own immutable Forge-to-Brain lifecycle linkage."""

    def latest_document_lifecycle_receipt(
        self,
        *,
        workspace_id: str,
        document_key: str,
    ) -> DocumentLifecycleReceipt | None:
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        document_key = validate_text(document_key, label="document key", maximum=1024)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM forge_document_lifecycle_receipts "
                "WHERE workspace_id=? AND document_key=? "
                "ORDER BY receipt_sequence DESC LIMIT 1",
                (workspace_id, document_key),
            ).fetchone()
        return _receipt_from_row(row) if row is not None else None

    def latest_active_document_lifecycle_receipts(
        self, *, workspace_id: str
    ) -> list[DocumentLifecycleReceipt]:
        """Return the exact bounded current active inventory for one workspace."""
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        with self._connect() as connection:
            rows = connection.execute(
                "WITH latest AS ("
                "SELECT receipt.*,row_number() OVER ("
                "PARTITION BY document_key ORDER BY receipt_sequence DESC"
                ") AS position FROM forge_document_lifecycle_receipts AS receipt "
                "WHERE workspace_id=?"
                ") SELECT * FROM latest WHERE position=1 AND state='active' "
                "ORDER BY document_key LIMIT ?",
                (workspace_id, MAX_PURGE_RECEIPTS + 1),
            ).fetchall()
        if len(rows) > MAX_PURGE_RECEIPTS:
            raise ForgeJobCapacityError("Workspace purge receipt inventory exceeds its bound")
        return [_receipt_from_row(row) for row in rows]

    def document_lifecycle_receipt_for_operation(
        self, *, operation_id: str
    ) -> DocumentLifecycleReceipt | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM forge_document_lifecycle_receipts WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
        return _receipt_from_row(row) if row is not None else None

    def latest_succeeded_workspace_purge_job(self, *, workspace_id: str) -> str | None:
        """Return the only durable authority used to resume a retained tombstone."""
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT job_id FROM forge_jobs WHERE workspace_id=? AND kind=? "
                "AND resource_key='workspace-purge' AND state='succeeded' "
                "AND plan_digest IS NOT NULL ORDER BY updated_at DESC LIMIT 1",
                (workspace_id, WORKSPACE_PURGE_KIND),
            ).fetchone()
        return str(row["job_id"]) if row is not None else None

    def workspace_purge_authority(
        self, *, workspace_id: str, job_id: str
    ) -> WorkspacePurgeAuthority | None:
        """Read the one terminal purge authority from its existing job row."""
        workspace_id = validate_text(workspace_id, label="workspace ID", maximum=64)
        job_id = validate_text(job_id, label="job ID", maximum=36)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT job_id,plan_digest,payload_json,items_total,items_completed,items_failed "
                "FROM forge_jobs "
                "WHERE job_id=? AND workspace_id=? AND kind=? AND resource_key='workspace-purge' "
                "AND state='succeeded' AND result_code='workspace_purged'",
                (job_id, workspace_id, WORKSPACE_PURGE_KIND),
            ).fetchone()
        return _workspace_purge_authority_from_row(row, workspace_id=workspace_id)

    def record_document_lifecycle_receipt(
        self,
        claim: ClaimedJob,
        *,
        receipt: DocumentLifecycleReceiptInput,
    ) -> DocumentLifecycleReceipt:
        _validate_receipt_input(receipt)
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = connection.execute(
                "SELECT * FROM forge_jobs WHERE job_id=?", (claim["job_id"],)
            ).fetchone()
            if (
                job is None
                or job["state"] != "running"
                or job["lease_owner"] != claim["lease_owner"]
                or int(job["lease_epoch"]) != claim["lease_epoch"]
                or float(job["lease_expires_at"] or 0) <= now
                or job["workspace_id"] != claim["workspace_id"]
            ):
                raise ForgeJobConflictError()
            existing = connection.execute(
                "SELECT * FROM forge_document_lifecycle_receipts WHERE operation_id=?",
                (receipt["operation_id"],),
            ).fetchone()
            if existing is not None:
                resolved = _receipt_from_row(existing)
                if _receipt_input_from_receipt(resolved) != receipt:
                    raise ForgeJobConflictError("Forge document lifecycle receipt conflicts")
                return resolved
            sequence = int(
                connection.execute(
                    "SELECT coalesce(max(receipt_sequence),0)+1 "
                    "FROM forge_document_lifecycle_receipts WHERE workspace_id=?",
                    (claim["workspace_id"],),
                ).fetchone()[0]
            )
            connection.execute(
                "INSERT INTO forge_document_lifecycle_receipts "
                "(operation_id,workspace_id,job_id,document_key,input_revision,"
                "expected_revision_id,source_id,revision_id,previous_revision_id,"
                "outcome,state,receipt_sequence,operation,accepted_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    receipt["operation_id"],
                    claim["workspace_id"],
                    claim["job_id"],
                    receipt["document_key"],
                    receipt["input_revision"],
                    receipt["expected_revision_id"],
                    receipt["source_id"],
                    receipt["revision_id"],
                    receipt["previous_revision_id"],
                    receipt["outcome"],
                    receipt["state"],
                    sequence,
                    receipt["operation"],
                    now,
                ),
            )
            row = connection.execute(
                "SELECT * FROM forge_document_lifecycle_receipts WHERE operation_id=?",
                (receipt["operation_id"],),
            ).fetchone()
            if row is None:
                raise ForgeJobConflictError("Forge document lifecycle receipt was not persisted")
            return _receipt_from_row(row)


__all__ = [
    "MAX_PURGE_RECEIPTS",
    "RepositoryReceiptsMixin",
]
