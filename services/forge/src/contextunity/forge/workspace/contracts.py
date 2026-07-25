# pyright: reportUnusedClass=false
"""Strict public and internal models for Forge workspace tools."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from contextunity.core.types import JsonDict
from pydantic import BaseModel, ConfigDict, Field

from contextunity.forge.jobs.contracts import JobState

CodeMapIndexState = Literal["current", "stale", "missing", "invalid"]


class _StrictModel(BaseModel):
    """Forbid uncontracted local MCP response fields."""

    model_config = ConfigDict(extra="forbid")


class CodeMapRefreshRequest(_StrictModel):
    """Durable metadata-only request for one Code Map refresh."""

    job_id: str
    workspace_id: str
    revision: str
    state: JobState
    subscription_tool: Literal["subscribe_workspace_job"] = "subscribe_workspace_job"


class CodeMapQueryResult(_StrictModel):
    """One bounded Code Map query result."""

    status: Literal["ready"] = "ready"
    index_state: Literal["current"] = "current"
    result_available: Literal[True] = True
    workspace_id: str
    index_fingerprint: str
    refreshed: bool
    operation: str
    result: JsonDict
    refresh_warning_code: str | None = None


class CodeMapPendingResult(_StrictModel):
    """Durable Code Map refresh receipt returned without blocking the caller."""

    status: Literal["pending"] = "pending"
    index_state: CodeMapIndexState
    result_available: bool
    workspace_id: str
    index_fingerprint: str
    refreshed: Literal[False] = False
    operation: str
    result: JsonDict
    job_id: str
    revision: str
    state: JobState
    subscription_tool: Literal["subscribe_workspace_job"] = "subscribe_workspace_job"


class CodeMapStaleResult(_StrictModel):
    """Read-only result or diagnostic from a non-current local index."""

    status: Literal["stale"] = "stale"
    index_state: Literal["stale", "missing", "invalid"]
    result_available: bool
    workspace_id: str
    index_fingerprint: str
    refreshed: Literal[False] = False
    operation: str
    result: JsonDict
    refresh_warning_code: str | None = None


CodeMapQueryResponse = CodeMapQueryResult | CodeMapPendingResult | CodeMapStaleResult


class WorkspaceJobStatus(_StrictModel):
    """Bounded public projection of one Forge maintenance job."""

    job_id: str
    workspace_id: str
    kind: str
    state: str
    resource_key_hash: str
    revision: str
    sequence: int = Field(ge=1)
    attempt: int = Field(ge=0)
    items_total: int = Field(ge=0)
    items_completed: int = Field(ge=0)
    items_failed: int = Field(ge=0)
    result_code: str | None = None
    error_code: str | None = None


class WorkspaceJobSubscription(_StrictModel):
    subscription_id: str
    job_id: str
    cursor: int = Field(ge=0)
    expires_at: float


class WorkspaceJobEvent(_StrictModel):
    event_seq: int = Field(ge=1)
    job_id: str
    kind: str
    state: str
    resource_key_hash: str
    timestamp: float
    result_code: str | None = None
    error_code: str | None = None


class WorkspaceJobEvents(_StrictModel):
    subscription_id: str
    events: list[WorkspaceJobEvent]
    next_cursor: int = Field(ge=0)


class AstGrepMatch(_StrictModel):
    """One bounded structural match under the trusted checkout."""

    path: str
    line: int = Field(ge=1)
    column: int = Field(ge=0)
    end_line: int = Field(ge=1)
    end_column: int = Field(ge=0)
    text: str
    text_truncated: bool


class AstGrepResult(_StrictModel):
    """Structured local ast-grep result without shell execution."""

    workspace_id: str
    language: str
    paths: list[str]
    match_count: int = Field(ge=0)
    truncated: bool
    matches: list[AstGrepMatch]


class CheckpointCodeMap(_StrictModel):
    """Code Map portion of a session checkpoint receipt."""

    status: Literal["queued", "skipped", "blocked"]
    job_id: str | None = None
    subscription_id: str | None = None
    index_fingerprint: str | None = None
    doctor_ok: bool | None = None
    parse_errors: int = Field(default=0, ge=0)


class CheckpointJob(_StrictModel):
    """One durable job observed by a resumable checkpoint receipt."""

    job_id: str
    kind: str
    state: JobState
    subscription_id: str | None = None


class CheckpointDocumentation(_StrictModel):
    """Documentation queue portion of a session checkpoint receipt."""

    status: Literal["queued", "skipped", "blocked"]
    paths: list[str] = Field(default_factory=list)
    deleted_source_paths: list[str] = Field(default_factory=list)
    job_ids: list[str] = Field(default_factory=list)
    subscription_ids: list[str] = Field(default_factory=list)


class SessionCheckpointReceipt(_StrictModel):
    """Idempotent summary of one local derived-surface checkpoint."""

    workspace_id: str
    changed_set_fingerprint: str
    reused: bool
    changed_paths: list[str]
    changed_path_count: int = Field(default=0, ge=0)
    changed_paths_truncated: bool = False
    unowned_paths: list[str]
    unowned_path_count: int = Field(default=0, ge=0)
    unowned_paths_truncated: bool = False
    code_map: CheckpointCodeMap
    documentation: CheckpointDocumentation
    jobs: list[CheckpointJob] = Field(default_factory=list)
    terminal_state: Literal[
        "not_applicable", "pending", "succeeded", "failed", "partial", "blocked"
    ] = "not_applicable"
    blockers: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class _ChangedPath:
    status: str
    path: str
    original_path: str | None = None


@dataclass(frozen=True)
class _DocumentationQueueOperation:
    """One indivisible refresh/delete unit for checkpoint queue batching."""

    paths: tuple[str, ...]
    deleted_source_paths: tuple[str, ...]

    @property
    def item_count(self) -> int:
        return len(self.paths) + len(self.deleted_source_paths)
