"""Public Code Map query dispatch and request/cancellation compatibility imports."""

from __future__ import annotations

import sqlite3
from contextvars import ContextVar
from typing import Literal, cast

from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import EnqueueResult
from contextunity.forge.workspace.code_map import index_builder, index_queries

from . import (
    code_map_currentness,
    code_map_query_execution,
    code_map_request,
    code_map_verification,
)
from .code_map_currentness import EnqueueCodeMapRefresh
from .code_map_operations import DoctorMode, execute_query, validate_query_parameters
from .code_map_query_symbols import enclosing_symbols
from .code_map_request import (
    QueryRequest,
    register_workspace_subprocess,
    require_workspace_request_remaining,
    run_code_map_request,
    run_workspace_request,
    run_workspace_request_with_preflight,
    unregister_workspace_subprocess,
    workspace_request_cancelled,
)
from .constants import MAX_INSPECT_SOURCE_CONTEXT_LINES, MAX_QUERY_DEPTH, MAX_QUERY_LIMIT
from .contracts import CodeMapIndexState, CodeMapQueryResponse, CodeMapStaleResult
from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from .identity import LocalWorkspace

_ORIGINAL_INDEX_CURRENT = code_map_currentness.index_current
_index_current = _ORIGINAL_INDEX_CURRENT
REQUEST_CONTROL = cast(
    ContextVar[QueryRequest | None], getattr(code_map_request, "_REQUEST_CONTROL")
)


def query_code_map(
    workspace: LocalWorkspace,
    *,
    operation: Literal[
        "analyze",
        "diff-impact",
        "doctor",
        "discover",
        "explain",
        "impact",
        "inspect",
        "neighbors",
        "overview",
        "path",
        "query",
        "slice",
        "unwired",
    ],
    selector: str | None,
    selector_to: str | None,
    depth: int | None,
    limit: int,
    direction: Literal["both", "in", "out"] | None,
    view: Literal["full", "paths-only", "summary"] | None,
    profile: Literal["runtime", "contract", "security", "config", "tests", "release"] | None,
    with_rationale: bool | None,
    refresh: Literal["auto", "force", "never"],
    enqueue_refresh: EnqueueCodeMapRefresh,
    query_text: str | None = None,
    match_mode: Literal["all", "any"] = "all",
    component: str | None = None,
    path_prefix: str | None = None,
    source_class: Literal["any", "production", "test"] | None = None,
    cursor: str | None = None,
    analysis_sql: str | None = None,
    mode: DoctorMode | None = None,
) -> CodeMapQueryResponse:
    """Return bounded local graph evidence while refresh remains out of band."""
    request = REQUEST_CONTROL.get() or QueryRequest()
    deadline = request.deadline
    current_override = _index_current
    if current_override is _ORIGINAL_INDEX_CURRENT:
        current_override = code_map_currentness.index_current
    deadline.require_remaining()
    max_depth = MAX_INSPECT_SOURCE_CONTEXT_LINES if operation == "inspect" else MAX_QUERY_DEPTH
    if depth is not None and (depth < 1 or depth > max_depth):
        raise LocalEvidenceInvalidArgumentError(f"depth must be between 1 and {max_depth}")
    if limit < 1 or limit > MAX_QUERY_LIMIT:
        raise LocalEvidenceInvalidArgumentError(f"limit must be between 1 and {MAX_QUERY_LIMIT}")
    validate_query_parameters(
        operation=operation,
        selector=selector,
        selector_to=selector_to,
        depth=depth,
        direction=direction,
        view=view,
        profile=profile,
        with_rationale=with_rationale,
        query_text=query_text,
        match_mode=match_mode,
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        cursor=cursor,
        analysis_sql=analysis_sql,
        mode=mode,
    )
    deadline.require_remaining()
    effective_depth = (2 if operation == "inspect" else 3) if depth is None else depth
    effective_direction: Literal["both", "in", "out"] = direction or "both"
    effective_view: Literal["full", "paths-only", "summary"] = view or "summary"
    effective_profile = profile or ("release" if operation == "diff-impact" else "runtime")
    database = code_map_currentness.index_database(workspace)
    doctor_request = operation == "doctor"
    active_certificate = (
        None if doctor_request else code_map_verification.active_generation(workspace)
    )
    stale_snapshot_read = doctor_request or refresh == "never"
    query_refresh: Literal["auto", "force", "never"] = "never" if doctor_request else refresh
    certificate = active_certificate
    index_fingerprint = ""
    index_state: CodeMapIndexState = "current"
    stale_diagnostic: JsonDict = {}
    source_revision: tuple[str, str] | None = (
        None if stale_snapshot_read else certificate.source_revision if certificate else None
    )
    if stale_snapshot_read:
        index_current = False
    elif certificate is not None:
        try:
            source_revision = code_map_currentness.source_revision(
                workspace.root, database, check=deadline.require_remaining
            )
        except (OSError, LocalEvidenceUnavailableError) as error:
            unavailable = (
                error
                if isinstance(error, LocalEvidenceUnavailableError)
                else LocalEvidenceUnavailableError("Unable to capture Code Map freshness")
            )
            return code_map_currentness.freshness_unavailable_result(
                workspace,
                operation=operation,
                database=database,
                error=unavailable,
                deadline=deadline,
            )
        index_current = certificate.source_current
    else:
        try:
            index_current = code_map_currentness.index_current_with_deadline(
                workspace, database, deadline, current=current_override
            )
        except LocalEvidenceUnavailableError as error:
            return code_map_currentness.freshness_unavailable_result(
                workspace, operation=operation, database=database, error=error, deadline=deadline
            )
    if not index_current:
        try:
            index_fingerprint, index_state, stale_diagnostic = (
                code_map_currentness.stale_index_diagnostic(workspace, database, request=request)
            )
        except LocalEvidenceUnavailableError as error:
            return code_map_currentness.freshness_unavailable_result(
                workspace, operation=operation, database=database, error=error, deadline=deadline
            )
        if stale_snapshot_read and index_state == "stale":
            stale_diagnostic = {
                "status": "stale",
                "database_state": "unchecked_source",
                "refresh_required": True,
            }
    mismatch = (
        certificate is not None
        and source_revision is not None
        and certificate.source_revision != source_revision
    )
    queued: EnqueueResult | None = None
    refresh_warning_code: str | None = None
    if query_refresh == "force" or query_refresh == "auto" and (not index_current or mismatch):
        queued, refresh_warning_code = code_map_currentness.try_enqueue_code_map_refresh(
            workspace,
            force=query_refresh == "force",
            bypass_debounce=index_state in {"missing", "invalid"},
            enqueue_refresh=enqueue_refresh,
        )
        deadline.require_remaining()
    if index_state in {"missing", "invalid"}:
        deadline.require_remaining()
        if queued is not None:
            return code_map_currentness.pending_result(
                workspace,
                operation=operation,
                queued=queued,
                index_state=index_state,
                index_fingerprint=index_fingerprint,
                result_available=False,
                result=stale_diagnostic,
            )
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state=code_map_currentness.stale_index_state(index_state),
            index_fingerprint=index_fingerprint,
            result_available=False,
            operation=operation,
            result=stale_diagnostic,
            refresh_warning_code=refresh_warning_code,
        )
    if certificate is not None and not stale_snapshot_read:
        index_current = certificate.source_current
    if (
        not stale_snapshot_read
        and certificate is None
        and current_override is _ORIGINAL_INDEX_CURRENT
    ):
        try:
            source_revision = code_map_currentness.source_revision(
                workspace.root, database, check=deadline.require_remaining
            )
        except (OSError, LocalEvidenceUnavailableError) as error:
            unavailable = (
                error
                if isinstance(error, LocalEvidenceUnavailableError)
                else LocalEvidenceUnavailableError("Unable to capture Code Map freshness")
            )
            return code_map_currentness.freshness_unavailable_result(
                workspace,
                operation=operation,
                database=database,
                error=unavailable,
                deadline=deadline,
            )
    if mismatch:
        stale_result: JsonDict = {
            "status": "stale",
            "database_state": "stale",
            "refresh_required": True,
        }
        if queued is not None:
            return code_map_currentness.pending_result(
                workspace,
                operation=operation,
                queued=queued,
                index_state="stale",
                index_fingerprint="",
                result_available=False,
                result=stale_result,
            )
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state="stale",
            index_fingerprint="",
            result_available=False,
            operation=operation,
            result=stale_result,
            refresh_warning_code=refresh_warning_code,
        )
    if certificate is None and source_revision is not None and not mismatch:
        try:
            certificate = code_map_verification.verify_snapshot(
                workspace, source_revision, check=deadline.require_remaining
            )
            index_current = certificate.source_current
        except LocalEvidenceUnavailableError:
            pass
    if not database.is_file():
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state="missing",
            index_fingerprint="",
            result_available=False,
            operation=operation,
            result={"status": "stale", "database_state": "missing", "refresh_required": True},
            refresh_warning_code=refresh_warning_code,
        )
    if not index_current and query_refresh == "auto" and queued is None:
        index_state = "stale"
        queued, refresh_warning_code = code_map_currentness.try_enqueue_code_map_refresh(
            workspace, force=False, bypass_debounce=False, enqueue_refresh=enqueue_refresh
        )
    code_map_query_execution.execute_query = execute_query
    return code_map_query_execution.execute_verified_query(
        workspace,
        request=request,
        database=database,
        operation=operation,
        selector=selector,
        selector_to=selector_to,
        depth=effective_depth,
        limit=limit,
        direction=effective_direction,
        view=effective_view,
        profile=effective_profile,
        with_rationale=bool(with_rationale),
        refresh=query_refresh,
        enqueue_refresh=enqueue_refresh,
        query_text=query_text,
        match_mode=match_mode,
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        cursor=cursor,
        analysis_sql=analysis_sql,
        mode=mode or "summary",
        index_current=index_current,
        index_state=index_state,
        index_fingerprint=index_fingerprint,
        stale_diagnostic=stale_diagnostic,
        queued=queued,
        refresh_warning_code=refresh_warning_code,
        certificate=certificate,
        source_revision=source_revision,
    )


__all__ = [
    "EnqueueCodeMapRefresh",
    "enclosing_symbols",
    "execute_query",
    "index_builder",
    "index_queries",
    "query_code_map",
    "register_workspace_subprocess",
    "require_workspace_request_remaining",
    "run_code_map_request",
    "run_workspace_request",
    "run_workspace_request_with_preflight",
    "sqlite3",
    "unregister_workspace_subprocess",
    "workspace_request_cancelled",
]
