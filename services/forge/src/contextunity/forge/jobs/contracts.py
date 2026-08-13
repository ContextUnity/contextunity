"""Closed contracts for Forge-local durable maintenance jobs."""

from __future__ import annotations

from typing import Literal, TypedDict

from contextunity.core.types import JsonDict

JobState = Literal["queued", "running", "succeeded", "failed", "superseded", "canceled"]
CODE_MAP_REFRESH_KIND = "workspace.code_map.refresh.v1"
DOCS_REFRESH_KIND = "docs.refresh.v1"
DOCS_DELETE_KIND = "docs.delete.v1"
DOCS_RENAME_KIND = "docs.rename.v1"
WORKSPACE_PURGE_KIND = "workspace.purge.v1"
ALLOWED_JOB_KINDS = frozenset(
    {
        CODE_MAP_REFRESH_KIND,
        DOCS_REFRESH_KIND,
        DOCS_DELETE_KIND,
        DOCS_RENAME_KIND,
        WORKSPACE_PURGE_KIND,
    }
)
COALESCIBLE_JOB_KINDS = frozenset({CODE_MAP_REFRESH_KIND})
TERMINAL_JOB_STATES = frozenset({"succeeded", "failed", "superseded", "canceled"})


class EnqueueResult(TypedDict):
    job_id: str
    state: JobState
    deduplicated: bool
    sequence: int
    revision: str


class SuccessorReplacementResult(EnqueueResult):
    outcome: Literal["admitted", "same_plan"]


class ClaimedJob(TypedDict):
    job_id: str
    workspace_id: str
    kind: str
    resource_key: str
    revision: str
    sequence: int
    payload: JsonDict
    attempt: int
    max_attempts: int
    plan_digest: str | None
    items_total: int
    items_completed: int
    items_failed: int
    lease_epoch: int
    lease_owner: str


DocumentLifecycleOperation = Literal["create", "replace", "reactivate", "delete"]
DocumentLifecycleOutcome = Literal["created", "replaced", "reactivated", "deleted"]
DocumentLifecycleState = Literal["active", "deleted"]


class DocumentLifecycleReceiptInput(TypedDict):
    operation_id: str
    document_key: str
    input_revision: str
    expected_revision_id: str | None
    source_id: str
    revision_id: str
    previous_revision_id: str | None
    operation: DocumentLifecycleOperation
    outcome: DocumentLifecycleOutcome
    state: DocumentLifecycleState


class DocumentLifecycleReceipt(DocumentLifecycleReceiptInput):
    workspace_id: str
    job_id: str
    receipt_sequence: int
    accepted_at: float


class WorkspacePurgePlanItem(TypedDict):
    operation_id: str
    document_key: str
    input_revision: str
    expected_revision_id: str | None
    source_id: str
    revision_id: str


class WorkspacePurgeAuthority(TypedDict):
    """Terminal job-row authority retained inside an exact purge tombstone."""

    job_id: str
    inventory_digest: str
    tombstone: str


class WorkspacePurgeFinalization(TypedDict):
    workspace_id: str
    tombstone: str
    job_id: str | None


class JobStatus(TypedDict):
    job_id: str
    workspace_id: str
    kind: str
    state: JobState
    resource_key_hash: str
    revision: str
    sequence: int
    attempt: int
    result_code: str | None
    error_code: str | None
    items_total: int
    items_completed: int
    items_failed: int
    created_at: float
    updated_at: float
    successor_job_id: str | None
    successor_state: JobState | None


class JobEvent(TypedDict):
    event_seq: int
    job_id: str
    kind: str
    state: JobState
    resource_key_hash: str
    timestamp: float
    result_code: str | None
    error_code: str | None


class SubscriptionResult(TypedDict):
    subscription_id: str
    job_id: str
    cursor: int
    expires_at: float


__all__ = [
    "ALLOWED_JOB_KINDS",
    "COALESCIBLE_JOB_KINDS",
    "CODE_MAP_REFRESH_KIND",
    "DOCS_REFRESH_KIND",
    "DOCS_DELETE_KIND",
    "DOCS_RENAME_KIND",
    "WORKSPACE_PURGE_KIND",
    "DocumentLifecycleOperation",
    "DocumentLifecycleOutcome",
    "DocumentLifecycleReceipt",
    "DocumentLifecycleReceiptInput",
    "DocumentLifecycleState",
    "WorkspacePurgeAuthority",
    "WorkspacePurgeFinalization",
    "WorkspacePurgePlanItem",
    "TERMINAL_JOB_STATES",
    "ClaimedJob",
    "EnqueueResult",
    "JobEvent",
    "JobState",
    "JobStatus",
    "SubscriptionResult",
]
