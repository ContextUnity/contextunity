# pyright: reportPrivateUsage=false
"""Compatibility facade for transport-independent Forge workspace services."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from contextunity.forge.config import get_config
from contextunity.forge.documentation.jobs import enqueue_doc_refresh_job as enqueue_doc_refresh
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract

from . import ast_search as _ast
from . import checkpoint_admission as _checkpoint_admission
from . import checkpoint_service as _checkpoint
from . import checkpoint_support as _checkpoint_support
from . import code_map_query as _code_map_query
from . import code_map_response as _response
from . import code_map_service as _code_map
from . import jobs_api as _jobs
from . import runtime as _runtime
from .constants import _MAX_CHECKPOINT_GIT_BYTES
from .contracts import (
    AstGrepResult,
    CodeMapIndexState,
    CodeMapPendingResult,
    CodeMapQueryResponse,
    CodeMapQueryResult,
    CodeMapRefreshRequest,
    CodeMapStaleResult,
    SessionCheckpointReceipt,
    WorkspaceJobEvents,
    WorkspaceJobStatus,
    WorkspaceJobSubscription,
)
from .identity import LocalWorkspace, run_git, workspace_lock

# Compatibility hooks used by focused tests and existing internal callers.
index_builder = _code_map_query.index_builder
index_queries = _code_map_query.index_queries
_MAX_OUTPUT_BYTES = _response._MAX_OUTPUT_BYTES
subprocess = _ast.subprocess
threading = _ast.threading
_run_ast_grep = _ast._run_ast_grep
_enqueue_code_map_refresh_impl = _code_map._enqueue_code_map_refresh


def _cache_root() -> Path:
    config = get_config()
    return Path(getattr(config, "workspace_cache_root", config.local_evidence_cache_root))


def _sync_runtime() -> None:
    _runtime.get_config = get_config
    _runtime._cache_root = _cache_root


def _workspace() -> LocalWorkspace:
    _sync_runtime()
    return _runtime._workspace()


def _sync_code_map() -> None:
    _code_map._workspace = _workspace
    _code_map.open_job_repository = open_job_repository


def _enqueue_code_map_refresh(
    workspace: LocalWorkspace,
    *,
    force: bool = False,
):
    _sync_code_map()
    return _enqueue_code_map_refresh_impl(workspace, force=force)


def code_map_build(
    force: Annotated[
        bool, Field(description="Queue a unique rebuild even when the current revision is indexed.")
    ] = False,
) -> CodeMapRefreshRequest:
    _sync_code_map()
    _code_map._enqueue_code_map_refresh = _enqueue_code_map_refresh
    return _code_map.code_map_build(force=force)


def code_map_query(
    operation: Annotated[
        Literal[
            "diff-impact",
            "doctor",
            "explain",
            "impact",
            "neighbors",
            "path",
            "query",
            "slice",
            "unwired",
        ],
        Field(description="Closed graph operation to execute."),
    ],
    selector: Annotated[
        str | None,
        Field(description="Node selector such as rpc:Service.Method, module:name, or file:path."),
    ] = None,
    selector_to: Annotated[
        str | None, Field(description="Destination selector; valid only for path queries.")
    ] = None,
    depth: Annotated[
        int | None, Field(ge=1, le=8, description="Traversal depth from 1 to 8.")
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum coherent graph items; default 80.")
    ] = 80,
    direction: Annotated[
        Literal["both", "in", "out"] | None,
        Field(description="Edge direction; accepted only for neighbors."),
    ] = None,
    view: Annotated[
        Literal["full", "paths-only", "summary"] | None,
        Field(description="Impact response detail; accepted only for impact."),
    ] = None,
    profile: Annotated[
        Literal["runtime", "contract", "security", "config", "tests", "release"] | None,
        Field(
            description="Deterministic risk/ranking lens for diff-impact, explain, impact, or path."
        ),
    ] = None,
    with_rationale: Annotated[
        bool | None,
        Field(description="Add a MemPalace rationale-query hint; accepted only for query."),
    ] = None,
    refresh: Annotated[
        Literal["auto", "force", "never"],
        Field(
            description=(
                "Reuse/rebuild policy. Stale auto/force returns status=pending with a durable "
                "job receipt; doctor+never returns a stale diagnostic."
            )
        ),
    ] = "auto",
) -> CodeMapQueryResponse:
    _sync_code_map()
    _code_map._enqueue_code_map_refresh = _enqueue_code_map_refresh
    return _code_map.code_map_query(
        operation=operation,
        selector=selector,
        selector_to=selector_to,
        depth=depth,
        limit=limit,
        direction=direction,
        view=view,
        profile=profile,
        with_rationale=with_rationale,
        refresh=refresh,
    )


def get_workspace_job_status(job_id: str) -> WorkspaceJobStatus:
    _jobs._workspace = _workspace
    _jobs.open_job_repository = open_job_repository
    return _jobs.get_workspace_job_status(job_id)


def subscribe_workspace_job(
    job_id: str,
    consumer_key: str,
    ttl_seconds: int = 300,
) -> WorkspaceJobSubscription:
    _jobs._workspace = _workspace
    _jobs.open_job_repository = open_job_repository
    return _jobs.subscribe_workspace_job(job_id, consumer_key, ttl_seconds)


async def read_workspace_job_events(
    subscription_id: str,
    limit: int = 20,
    wait_ms: int = 0,
) -> WorkspaceJobEvents:
    _jobs._workspace = _workspace
    _jobs.open_job_repository = open_job_repository
    return await _jobs.read_workspace_job_events(subscription_id, limit, wait_ms)


def acknowledge_workspace_job_events(subscription_id: str, cursor: int) -> None:
    _jobs._workspace = _workspace
    _jobs.open_job_repository = open_job_repository
    _jobs.acknowledge_workspace_job_events(subscription_id, cursor)


def ast_grep_search(
    pattern: Annotated[
        str,
        Field(
            min_length=1,
            max_length=4096,
            description="Valid ast-grep code pattern using metavariables such as $X or $$$ARGS.",
        ),
    ],
    language: Annotated[
        Literal["javascript", "python", "typescript"],
        Field(description="Parser language for the structural pattern."),
    ],
    paths: Annotated[
        list[str] | None,
        Field(
            description=(
                "Up to 16 repository-relative files/directories; defaults to source roots."
            )
        ),
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum returned matches; default 50.")
    ] = 50,
    timeout_seconds: Annotated[
        int, Field(ge=1, le=30, description="Subprocess timeout in seconds; default 10.")
    ] = 10,
) -> AstGrepResult:
    _ast._workspace = _workspace
    _ast._run_ast_grep = _run_ast_grep
    return _ast.ast_grep_search(pattern, language, paths, limit, timeout_seconds)


def _sync_checkpoint() -> None:
    _checkpoint._workspace = _workspace
    _checkpoint.workspace_lock = workspace_lock
    _checkpoint_admission.run_git = run_git
    _checkpoint_admission.enqueue_doc_refresh = enqueue_doc_refresh
    _checkpoint_admission._enqueue_code_map_refresh = _enqueue_code_map_refresh
    _checkpoint_admission._MAX_CHECKPOINT_GIT_BYTES = _MAX_CHECKPOINT_GIT_BYTES
    _checkpoint_support.open_job_repository = open_job_repository


def session_checkpoint(
    expected_paths: Annotated[
        list[str] | None,
        Field(
            max_length=256,
            description=(
                "Up to 256 changed paths to process; other changes are reported as unowned."
            ),
        ),
    ] = None,
    refresh_code_map: Annotated[
        Literal["auto", "force", "skip"],
        Field(description="Code Map refresh policy; default auto."),
    ] = "auto",
    refresh_docs: Annotated[
        Literal["auto", "skip"],
        Field(description="Whether to enqueue changed documentation metadata."),
    ] = "auto",
    include_untracked: Annotated[
        bool, Field(description="Include untracked files in the changed set; default true.")
    ] = True,
) -> SessionCheckpointReceipt:
    require_local_mcp_write_contract()
    _sync_checkpoint()
    return _checkpoint.session_checkpoint(
        expected_paths=expected_paths,
        refresh_code_map=refresh_code_map,
        refresh_docs=refresh_docs,
        include_untracked=include_untracked,
    )


# Internal compatibility exports retained for focused tests during the module split.
_as_json_dict = _response._as_json_dict
_validate_result_bounds = _response._validate_result_bounds
_budget_code_map_result = _response._budget_code_map_result
_index_current = _code_map_query._index_current
_query_result = _code_map_query.query_code_map
_parse_git_status = _checkpoint_support._parse_git_status
_checkpoint_changed_set_fingerprint = _checkpoint_support._checkpoint_changed_set_fingerprint
_checkpoint_queue_batches = _checkpoint_support._checkpoint_queue_batches

__all__ = [
    "CodeMapIndexState",
    "CodeMapPendingResult",
    "CodeMapQueryResponse",
    "CodeMapQueryResult",
    "CodeMapRefreshRequest",
    "CodeMapStaleResult",
    "WorkspaceJobStatus",
    "WorkspaceJobSubscription",
    "WorkspaceJobEvents",
    "AstGrepResult",
    "SessionCheckpointReceipt",
    "code_map_build",
    "code_map_query",
    "ast_grep_search",
    "get_workspace_job_status",
    "subscribe_workspace_job",
    "read_workspace_job_events",
    "acknowledge_workspace_job_events",
    "session_checkpoint",
]
