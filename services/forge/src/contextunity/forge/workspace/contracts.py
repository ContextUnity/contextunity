"""Strict public and internal models for Forge workspace tools."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from contextunity.core.types import JsonDict
from pydantic import BaseModel, ConfigDict, Field, model_validator

from contextunity.forge.jobs.contracts import JobState
from contextunity.forge.workspace.worktree_contracts import (
    SnapshotDiffSummary,
    SnapshotFingerprint,
    WorktreeDiffResponse,
    WorktreeEntry,
    WorktreeInitResponse,
    WorktreeListResponse,
    WorktreePurgeResponse,
    WorktreeRequest,
    WorktreeResponse,
    WorktreeStore,
)

__all__ = [
    "SnapshotDiffSummary",
    "SnapshotFingerprint",
    "WorktreeDiffResponse",
    "WorktreeEntry",
    "WorktreeInitResponse",
    "WorktreeListResponse",
    "WorktreePurgeResponse",
    "WorktreeRequest",
    "WorktreeResponse",
    "WorktreeStore",
    "_ChangedPath",
    "_DocumentationQueueOperation",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


CodeMapIndexState = Literal["current", "stale", "missing", "invalid"]

_SELECTOR_IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"
_SELECTOR_MODULE_TOKEN = rf"{_SELECTOR_IDENTIFIER}(?:\.{_SELECTOR_IDENTIFIER})*"
_SELECTOR_NAME_TOKEN = r"[A-Za-z_][A-Za-z0-9_.-]*"
_REPLACEMENT_SELECTOR_TOKEN_PATTERNS = {
    "module": _SELECTOR_MODULE_TOKEN,
    "symbol": _SELECTOR_MODULE_TOKEN,
    "import": _SELECTOR_MODULE_TOKEN,
    "entrypoint": _SELECTOR_NAME_TOKEN,
    "config": _SELECTOR_NAME_TOKEN,
}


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


class CodeMapDoctorUncheckedResult(_StrictModel):
    """A readable Doctor result whose source currentness was not checked."""

    status: Literal["ready"] = "ready"
    index_state: Literal["unchecked"] = "unchecked"
    result_available: Literal[True] = True
    workspace_id: str
    index_fingerprint: str
    refreshed: Literal[False] = False
    operation: Literal["doctor"] = "doctor"
    result: JsonDict
    evidence_currentness: Literal["unchecked_source"] = "unchecked_source"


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
    evidence_currentness: Literal["unchecked_source"] | None = None
    refresh_warning_code: str | None = None


CodeMapQueryResponse = (
    CodeMapQueryResult | CodeMapDoctorUncheckedResult | CodeMapPendingResult | CodeMapStaleResult
)


DiscoveryReason = Literal[
    "exact_identifier",
    "qualified_identifier",
    "all_terms",
    "partial_terms",
    "path_term",
    "production_class",
    "test_class",
]
DiscoveryIncompleteReason = Literal[
    "excluded_files",
    "pruned_directories",
    "parse_errors",
    "generated_excluded",
]


class CodeMapDiscoveryCandidate(_StrictModel):
    public_node_id: str
    selector: str
    kind: str
    name: str
    qualname: str
    path: str
    line: int = Field(ge=1)
    source_class: Literal["production", "test"]
    bm25_score_micros: int
    match_reasons: list[DiscoveryReason] = Field(max_length=8)


class CodeMapDiscoveryResponse(_StrictModel):
    candidates: list[CodeMapDiscoveryCandidate] = Field(max_length=100)
    total: int = Field(ge=0)
    page_state: Literal["results", "empty", "exhausted"]
    next_cursor: str | None = Field(default=None, max_length=2048)
    truncated: bool
    index_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    corpus_status: Literal["complete", "incomplete"]
    incomplete_reasons: list[DiscoveryIncompleteReason]


class RemovalForbidden(_StrictModel):
    kind: Literal["module_path", "symbol", "import", "entrypoint", "config"]
    value: str = Field(min_length=1, max_length=512)
    replacement_selector: str = Field(min_length=1, max_length=512)

    @model_validator(mode="after")
    def validate_replacement_selector(self) -> "RemovalForbidden":
        expected = {
            "module_path": "module",
            "symbol": "symbol",
            "import": "import",
            "entrypoint": "entrypoint",
            "config": "config",
        }[self.kind]
        prefix, separator, value = self.replacement_selector.partition(":")
        if not separator or prefix != expected or not value:
            raise ValueError(f"{self.kind} requires a {expected}: replacement selector")
        if not re.fullmatch(_REPLACEMENT_SELECTOR_TOKEN_PATTERNS[expected], value):
            raise ValueError(f"{self.kind} replacement selector token is invalid")
        return self


class RemovalProofRequest(_StrictModel):
    baseline_revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    corpus_paths: list[str] = Field(min_length=1, max_length=32)
    forbidden: list[RemovalForbidden] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_corpus_paths(self) -> "RemovalProofRequest":
        from pathlib import PurePosixPath

        for raw in self.corpus_paths:
            path = PurePosixPath(raw)
            if not raw or len(raw) > 512 or path.is_absolute() or ".." in path.parts:
                raise ValueError("corpus path must be a bounded repository-relative path")
        return self


class RemovalDimension(_StrictModel):
    name: Literal["graph", "residual", "git", "replacement"]
    status: Literal[
        "passed",
        "failed",
        "not_found",
        "incomplete",
        "truncated",
        "unresolved",
        "fingerprint_changed",
    ]
    finding_count: int = Field(ge=0)


class RemovalFinding(_StrictModel):
    dimension: Literal["graph", "residual", "git", "replacement"]
    kind: str
    value: str
    path: str | None = None
    line: int | None = Field(default=None, ge=1)
    evidence: str | None = None


class RemovalReplacement(_StrictModel):
    selector: str
    status: Literal["resolved", "unresolved", "ambiguous"]


class RemovalProofResponse(_StrictModel):
    outcome: Literal[
        "static_absence_proven",
        "unresolved",
        "not_found_in_graph",
        "incomplete_corpus",
        "truncated",
        "replacement_unproven",
    ]
    baseline_revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    worktree_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    corpus_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    dimensions: list[RemovalDimension] = Field(min_length=4, max_length=4)
    findings: list[RemovalFinding]
    replacements: list[RemovalReplacement]
    excluded_count: int = Field(ge=0)
    generated_count: int = Field(ge=0)
    parse_failed_count: int = Field(ge=0)
    truncated: bool

    @model_validator(mode="after")
    def validate_proven_state(self) -> "RemovalProofResponse":
        expected_dimensions = {"graph", "residual", "git", "replacement"}
        dimensions_by_name = {item.name: item for item in self.dimensions}
        if (
            len(dimensions_by_name) != len(self.dimensions)
            or set(dimensions_by_name) != expected_dimensions
        ):
            raise ValueError("removal proof requires exactly one of each proof dimension")
        finding_counts = {name: 0 for name in expected_dimensions}
        for finding in self.findings:
            finding_counts[finding.dimension] += 1
        if any(
            dimensions_by_name[name].finding_count != finding_counts[name]
            for name in expected_dimensions
        ):
            raise ValueError("removal proof dimension finding counts must reconcile findings")
        if self.outcome == "static_absence_proven" and (
            self.truncated
            or self.excluded_count
            or self.generated_count
            or self.parse_failed_count
            or any(item.status != "passed" for item in self.dimensions)
            or self.findings
            or not self.replacements
            or any(item.status != "resolved" for item in self.replacements)
        ):
            raise ValueError("static absence requires complete clean evidence")
        return self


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


class AstGrepSymbol(_StrictModel):
    """Exact current Code Map symbol enclosing one structural match."""

    selector: str
    kind: str
    name: str
    qualname: str
    path: str
    line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class AstGrepMatch(_StrictModel):
    """One bounded structural match under the trusted checkout."""

    path: str
    line: int = Field(ge=1)
    column: int = Field(ge=0)
    end_line: int = Field(ge=1)
    end_column: int = Field(ge=0)
    text: str
    text_truncated: bool
    symbol: AstGrepSymbol | None = None


class AstGrepResult(_StrictModel):
    """Structured local ast-grep result without shell execution."""

    workspace_id: str
    language: str
    paths: list[str]
    match_count: int = Field(ge=0)
    truncated: bool
    code_map_index_state: CodeMapIndexState
    index_fingerprint: str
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
    """Documentation queue portion of a checkpoint receipt."""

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
class ChangedPath:
    status: str
    path: str
    original_path: str | None = None


@dataclass(frozen=True)
class DocumentationQueueOperation:
    """One indivisible refresh/delete unit for checkpoint queue batching."""

    paths: tuple[str, ...]
    deleted_source_paths: tuple[str, ...]

    @property
    def item_count(self) -> int:
        return len(self.paths) + len(self.deleted_source_paths)


_ChangedPath = ChangedPath
_DocumentationQueueOperation = DocumentationQueueOperation
