"""Append-only document lifecycle receipt persistence."""

from __future__ import annotations

import sqlite3
import time
from uuid import UUID

from .contracts import (
    ClaimedJob,
    DocumentLifecycleOperation,
    DocumentLifecycleOutcome,
    DocumentLifecycleReceipt,
    DocumentLifecycleReceiptInput,
    DocumentLifecycleState,
)
from .errors import ForgeJobConflictError, ForgeJobInvalidArgumentError
from .repository_contract import validate_text
from .repository_storage import RepositoryStorageMixin


def _validate_receipt_input(receipt: DocumentLifecycleReceiptInput) -> None:
    validate_text(receipt["document_key"], label="document key", maximum=1024)
    if (
        len(receipt["input_revision"]) != 64
        or receipt["input_revision"].lower() != receipt["input_revision"]
    ):
        raise ForgeJobInvalidArgumentError("Invalid document input revision")
    try:
        UUID(receipt["operation_id"])
        UUID(receipt["source_id"])
        UUID(receipt["revision_id"])
        if receipt["expected_revision_id"] is not None:
            UUID(receipt["expected_revision_id"])
        if receipt["previous_revision_id"] is not None:
            UUID(receipt["previous_revision_id"])
    except ValueError as error:
        raise ForgeJobInvalidArgumentError("Invalid document lifecycle receipt UUID") from error


def _receipt_from_row(row: sqlite3.Row) -> DocumentLifecycleReceipt:
    operation_value = str(row["operation"])
    outcome_value = str(row["outcome"])
    state_value = str(row["state"])
    if operation_value == "create":
        operation: DocumentLifecycleOperation = "create"
    elif operation_value == "replace":
        operation = "replace"
    elif operation_value == "reactivate":
        operation = "reactivate"
    elif operation_value == "delete":
        operation = "delete"
    else:
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid")
    if outcome_value == "created":
        outcome: DocumentLifecycleOutcome = "created"
    elif outcome_value == "replaced":
        outcome = "replaced"
    elif outcome_value == "reactivated":
        outcome = "reactivated"
    elif outcome_value == "deleted":
        outcome = "deleted"
    else:
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid")
    if state_value == "active":
        state: DocumentLifecycleState = "active"
    elif state_value == "deleted":
        state = "deleted"
    else:
        raise ForgeJobConflictError("Persisted document lifecycle receipt is invalid")
    return {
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
                if (
                    _receipt_input_from_receipt(resolved) != receipt
                    or resolved["job_id"] != claim["job_id"]
                ):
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


__all__ = ["RepositoryReceiptsMixin"]
