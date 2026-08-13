"""Strict request and response models for sibling worktree operations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


@dataclass(frozen=True)
class CommonDirectoryIdentity:
    """Canonical Git common-directory identity captured from an open descriptor."""

    path: Path
    device: int
    inode: int


@dataclass(frozen=True)
class LocalWorkspace:
    """One launcher-owned, canonical ContextUnity worktree."""

    root: Path
    workspace_root: Path
    cache_dir: Path
    workspace_id: str
    common_dir: Path | None = None
    common_dir_identity: CommonDirectoryIdentity | None = None
    instance_token: str = ""


@dataclass(frozen=True)
class WorkspaceManifest:
    """Validated durable identity for one locally initialized worktree."""

    version: int
    workspace_id: str
    root: Path
    common_dir: Path
    common_dir_identity: CommonDirectoryIdentity
    instance_token: str


class _StrictModel(BaseModel):
    """Forbid uncontracted local MCP response fields."""

    model_config = ConfigDict(extra="forbid")


class WorktreeRequest(_StrictModel):
    """Closed stdio-only action request for persisted sibling worktree evidence."""

    action: Literal["list", "init", "purge", "diff"]
    path: str | None = Field(default=None, min_length=1, max_length=2048)
    workspace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}$")
    other_workspace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}$")
    limit: int | None = Field(default=None, ge=1, le=100, strict=True)

    @model_validator(mode="after")
    def validate_action_fields(self) -> "WorktreeRequest":
        supplied = {
            name
            for name, value in {
                "path": self.path,
                "workspace_id": self.workspace_id,
                "other_workspace_id": self.other_workspace_id,
                "limit": self.limit,
            }.items()
            if value is not None
        }
        allowed: set[str] = {
            "list": set[str](),
            "init": {"path"},
            "purge": {"workspace_id"},
            "diff": {"workspace_id", "other_workspace_id", "limit"},
        }[self.action]
        if supplied - allowed:
            unexpected = ", ".join(sorted(supplied - allowed))
            raise ValueError(f"{self.action} does not accept {unexpected}")
        required: set[str] = {
            "list": set[str](),
            "init": set[str](),
            "purge": {"workspace_id"},
            "diff": {"workspace_id", "other_workspace_id"},
        }[self.action]
        if missing := required - supplied:
            raise ValueError(f"{self.action} requires {', '.join(sorted(missing))}")
        if self.action == "diff" and self.workspace_id == self.other_workspace_id:
            raise ValueError("diff requires distinct workspace identities")
        return self


class WorktreeStore(_StrictModel):
    """Safe persisted-store status without exposing an on-disk path."""

    present: bool
    corpus_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    index_version: str | None = Field(default=None, pattern=r"^[0-9a-f]{12}$")


class WorktreeEntry(_StrictModel):
    workspace_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    root: str
    state: Literal["active", "uninitialized", "orphaned"]
    jobs_store_present: bool
    code_map: WorktreeStore


class WorktreeListResponse(_StrictModel):
    action: Literal["list"] = "list"
    worktrees: list[WorktreeEntry] = Field(max_length=128)


class WorktreeInitResponse(_StrictModel):
    action: Literal["init"] = "init"
    worktree: WorktreeEntry


class WorktreePurgeResponse(_StrictModel):
    action: Literal["purge"] = "purge"
    workspace_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    job_id: str
    status: Literal["purged"] = "purged"


class SnapshotFingerprint(_StrictModel):
    workspace_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    corpus_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    index_version: str = Field(pattern=r"^[0-9a-f]{12}$")


class SnapshotDiffSummary(_StrictModel):
    added_count: int = Field(ge=0)
    removed_count: int = Field(ge=0)
    changed_count: int = Field(default=0, ge=0)
    added: list[str] = Field(max_length=100)
    removed: list[str] = Field(max_length=100)
    changed: list[str] = Field(default_factory=list, max_length=100)


class WorktreeDiffResponse(_StrictModel):
    action: Literal["diff"] = "diff"
    base: SnapshotFingerprint
    other: SnapshotFingerprint
    files: SnapshotDiffSummary
    nodes: SnapshotDiffSummary
    edges: SnapshotDiffSummary
    truncated: bool


WorktreeResponse = (
    WorktreeListResponse | WorktreeInitResponse | WorktreePurgeResponse | WorktreeDiffResponse
)
