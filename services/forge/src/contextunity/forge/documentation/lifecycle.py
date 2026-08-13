"""Fenced documentation lifecycle identity and receipt recognition."""

from __future__ import annotations

import unicodedata
import uuid

from contextunity.forge.jobs.contracts import (
    ClaimedJob,
    DocumentLifecycleOperation,
    DocumentLifecycleReceipt,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError

_DOCUMENT_LIFECYCLE_OPERATION_NAMESPACE = uuid.UUID("d2b3e34e-4ec8-5e92-8919-078e0cb0a593")


def document_lifecycle_operation_id(
    *,
    workspace_id: str,
    job_id: str,
    document_key: str,
    operation: DocumentLifecycleOperation,
    input_revision: str,
) -> uuid.UUID:
    """Derive the stable operation identity fenced to one job and source revision."""
    values = (
        "forge-document-lifecycle-operation/v1",
        workspace_id,
        job_id,
        document_key,
        operation,
        input_revision,
    )
    if any(unicodedata.normalize("NFC", value) != value or "\x00" in value for value in values):
        raise ForgeJobHandlerError("invalid_document_lifecycle_operation", retryable=False)
    return uuid.uuid5(_DOCUMENT_LIFECYCLE_OPERATION_NAMESPACE, "\0".join(values))


def receipt_completes_operation(
    receipt: DocumentLifecycleReceipt,
    *,
    claim: ClaimedJob,
    document_key: str,
    operation: DocumentLifecycleOperation,
    input_revision: str,
) -> bool:
    """Recognize a durable side effect from this exact job after a worker crash."""
    if (
        receipt["job_id"] != claim["job_id"]
        or receipt["document_key"] != document_key
        or receipt["operation"] != operation
        or receipt["input_revision"] != input_revision
    ):
        return False
    expected_operation_id = document_lifecycle_operation_id(
        workspace_id=claim["workspace_id"],
        job_id=claim["job_id"],
        document_key=document_key,
        operation=operation,
        input_revision=input_revision,
    )
    return receipt["operation_id"] == str(expected_operation_id)
