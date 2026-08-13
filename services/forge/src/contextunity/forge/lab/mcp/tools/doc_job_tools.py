"""Bounded MCP metadata surface for durable documentation jobs."""

from __future__ import annotations

from typing import Annotated, Literal

from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from contextunity.forge.documentation.contracts import DocJobResult
from contextunity.forge.documentation.jobs import (
    enqueue_doc_delete_job,
    enqueue_doc_refresh_job,
    enqueue_doc_rename_job,
)
from contextunity.forge.documentation.jobs import (
    get_doc_job_status as read_doc_job_status,
)
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract

# These are kind-owned, bounded worker outcomes. Raw persisted error text is
# never returned because an unhandled exception may contain paths or secrets.
type DocJobFailureReason = Literal[
    "invalid_payload",
    "source_recreated",
    "deletion_target_limit",
    "invalid_documentation_target",
    "documentation_delete_conflict",
    "source_outside_workspace",
    "invalid_source",
    "source_too_large",
    "source_revision_changed",
    "documentation_refresh_failed",
    "invalid_discovery",
    "no_sources",
    "workspace_changed",
    "operation_set_changed",
    "documentation_item_failed",
    "invalid_kind",
    "unregistered_kind",
    "invalid_job_contract",
    "handler_failed",
    "unknown_failure",
]
_SAFE_DOC_JOB_FAILURE_REASONS: tuple[DocJobFailureReason, ...] = (
    "invalid_payload",
    "source_recreated",
    "deletion_target_limit",
    "invalid_documentation_target",
    "documentation_delete_conflict",
    "source_outside_workspace",
    "invalid_source",
    "source_too_large",
    "source_revision_changed",
    "documentation_refresh_failed",
    "invalid_discovery",
    "no_sources",
    "workspace_changed",
    "operation_set_changed",
    "documentation_item_failed",
    "invalid_kind",
    "unregistered_kind",
    "invalid_job_contract",
    "handler_failed",
    "unknown_failure",
)


def _allowlisted_failure_reason(value: object) -> DocJobFailureReason:
    """Return only a known worker code; never expose persisted exception text."""
    if isinstance(value, str):
        for reason in _SAFE_DOC_JOB_FAILURE_REASONS:
            if value == reason:
                return reason
    return "unknown_failure"


def enqueue_doc_refresh(
    paths: Annotated[
        list[str] | None,
        Field(description="Workspace-relative changed documentation paths to refresh."),
    ] = None,
    deleted_source_paths: Annotated[
        list[str] | None,
        Field(description="Exact deleted admissible documentation source paths to clean up."),
    ] = None,
    service: Annotated[
        str | None,
        Field(
            description=(
                "Optional canonical service filter such as contextunity.forge; "
                "cannot be combined with explicit paths."
            )
        ),
    ] = None,
    force: Annotated[
        bool, Field(description="Reprocess an unchanged revision; default false.")
    ] = False,
) -> DocJobResult:
    """Enqueue `_doc` refresh/cleanup metadata without reading source files."""
    require_local_mcp_write_contract()
    return enqueue_doc_refresh_job(
        service=service,
        force=force,
        paths=paths,
        deleted_source_paths=deleted_source_paths,
    )


def enqueue_doc_delete(
    source_paths: Annotated[
        list[str],
        Field(description="Exact deleted admissible documentation source paths to remove."),
    ],
) -> DocJobResult:
    """Enqueue exact deleted admissible documentation source cleanup without running a worker."""
    require_local_mcp_write_contract()
    return enqueue_doc_delete_job(source_paths)


def enqueue_doc_rename(
    from_source_path: Annotated[
        str, Field(description="Exact old indexed source path to remove first.")
    ],
    replacement_path: Annotated[
        str, Field(description="Workspace-relative replacement document path to refresh.")
    ],
) -> DocJobResult:
    """Enqueue ordered old-source cleanup plus one replacement-source refresh."""
    require_local_mcp_write_contract()
    return enqueue_doc_rename_job(from_source_path, replacement_path)


class DocJobStatusResponse(BaseModel):
    """Sanitized public projection of durable documentation job state."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    status: str
    files_total: int = Field(ge=0)
    files_completed: int = Field(ge=0)
    files_failed: int = Field(ge=0)
    error_code: str | None = None
    error: str | None = None
    failure_reason: DocJobFailureReason | None = None
    successor_job_id: str | None = None
    successor_state: str | None = None


def get_doc_job_status(
    job_id: Annotated[str, Field(description="Durable job ID returned by an enqueue tool.")],
) -> DocJobStatusResponse:
    """Read bounded job metadata with an allowlisted failure reason only."""
    status = read_doc_job_status(job_id)
    state = str(status["status"])
    has_error = status["error"] is not None
    failure_reason: DocJobFailureReason | None = None
    if state == "not_found":
        error_code = "FORGE_DOC_JOB_NOT_FOUND"
        safe_error = "No matching documentation job"
    elif state == "failed" and has_error:
        error_code = "FORGE_DOC_JOB_FAILED"
        failure_reason = _allowlisted_failure_reason(status["error"])
        safe_error = "Documentation job failed; inspect local worker logs"
    else:
        error_code = None
        safe_error = None
    return DocJobStatusResponse(
        job_id=status["job_id"],
        status=state,
        files_total=status["files_total"],
        files_completed=status["files_completed"],
        files_failed=status["files_failed"],
        error_code=error_code,
        error=safe_error,
        failure_reason=failure_reason,
        successor_job_id=status.get("successor_job_id"),
        successor_state=status.get("successor_state"),
    )


def register(mcp: FastMCP) -> None:
    """Register metadata-only documentation job tools."""
    queue_write = {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    }
    read_only = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    mcp.tool(
        name="enqueue_doc_refresh",
        title="Queue Documentation Refresh",
        description=(
            "Queue _doc refresh and exact cleanup metadata, returning a durable job ID "
            "immediately. It does not run the documentation worker or read source files; "
            "use force only when the same revision remains stale."
        ),
        tags={"docs", "ingestion"},
        annotations={**queue_write, "title": "Queue Documentation Refresh"},
    )(enqueue_doc_refresh)
    mcp.tool(
        name="enqueue_doc_delete",
        title="Queue Documentation Deletion",
        description=(
            "Queue cleanup for exact deleted admissible documentation source paths and return "
            "a durable job ID immediately. It does not run a worker; use only after "
            "source deletion."
        ),
        tags={"docs", "ingestion"},
        annotations={**queue_write, "title": "Queue Documentation Deletion"},
    )(enqueue_doc_delete)
    mcp.tool(
        name="enqueue_doc_rename",
        title="Queue Documentation Rename",
        description=(
            "Queue ordered cleanup of one old indexed source followed by refresh of its "
            "replacement path. Returns immediately with job metadata and does not run the "
            "documentation worker."
        ),
        tags={"docs", "ingestion"},
        annotations={**queue_write, "title": "Queue Documentation Rename"},
    )(enqueue_doc_rename)
    mcp.tool(
        name="get_doc_job_status",
        title="Get Documentation Job Status",
        description=(
            "Read bounded durable status for one documentation job ID returned by an enqueue "
            "tool. Use after an enqueue error or suspected stall; this does not run or retry "
            "the worker."
        ),
        tags={"docs", "query"},
        annotations={**read_only, "title": "Get Documentation Job Status"},
    )(get_doc_job_status)


__all__ = [
    "enqueue_doc_delete",
    "enqueue_doc_refresh",
    "enqueue_doc_rename",
    "get_doc_job_status",
    "register",
]
