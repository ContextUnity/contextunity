"""Verified SQLite execution and stale projection for Code Map queries."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from contextunity.core.types import JsonDict

from contextunity.forge.jobs.contracts import EnqueueResult

from . import code_map_currentness, code_map_verification
from .code_map import index_inventory, index_queries
from .code_map.index_model import metadata
from .code_map.index_schema import SCHEMA_VERSION
from .code_map_currentness import EnqueueCodeMapRefresh
from .code_map_doctor import changed_source_path_diagnostic
from .code_map_operations import execute_query
from .code_map_request import QueryRequest
from .code_map_response import as_json_dict, budget_code_map_result, validate_result_bounds
from .contracts import (
    CodeMapDoctorUncheckedResult,
    CodeMapIndexState,
    CodeMapQueryResponse,
    CodeMapQueryResult,
    CodeMapStaleResult,
)
from .exceptions import LocalEvidenceQueryTimeoutError, LocalEvidenceUnavailableError
from .identity import LocalWorkspace

QUERY_PROGRESS_OPCODES = 1_000


def execute_verified_query(
    workspace: LocalWorkspace,
    *,
    request: QueryRequest,
    database: Path,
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
    depth: int,
    limit: int,
    direction: Literal["both", "in", "out"],
    view: Literal["full", "paths-only", "summary"],
    profile: Literal["runtime", "contract", "security", "config", "tests", "release"],
    with_rationale: bool,
    refresh: Literal["auto", "force", "never"],
    enqueue_refresh: EnqueueCodeMapRefresh,
    query_text: str | None,
    match_mode: Literal["all", "any"],
    component: str | None,
    path_prefix: str | None,
    source_class: Literal["any", "production", "test"] | None,
    cursor: str | None,
    analysis_sql: str | None,
    mode: Literal["summary", "candidates", "audit"],
    index_current: bool,
    index_state: CodeMapIndexState,
    index_fingerprint: str,
    stale_diagnostic: JsonDict,
    queued: EnqueueResult | None,
    refresh_warning_code: str | None,
    certificate: code_map_verification.VerifiedGeneration | None,
    source_revision: tuple[str, str] | None,
) -> CodeMapQueryResponse:
    """Execute one request on an identity-bound SQLite snapshot and project stale evidence."""
    deadline = request.deadline
    source_changed = False
    source_capture_stale = False
    try:
        with code_map_verification.database_connection(
            workspace, expected=certificate.database_generation if certificate is not None else None
        ) as (connection, _generation):
            request.bind(connection)
            connection.set_progress_handler(deadline.progress, QUERY_PROGRESS_OPCODES)
            try:
                with connection:
                    connection.execute("BEGIN")
                    deadline.require_remaining()
                    revision_kind, revision = source_revision or (
                        "corpus",
                        metadata(connection, "corpus_hash") or "",
                    )
                    if (
                        certificate is not None
                        and code_map_verification.database_generation_for_workspace(workspace)
                        != certificate.database_generation
                    ):
                        return CodeMapStaleResult(
                            workspace_id=workspace.workspace_id,
                            index_state="stale",
                            index_fingerprint="",
                            result_available=False,
                            operation=operation,
                            result={
                                "status": "stale",
                                "database_state": "generation_changed",
                                "refresh_required": True,
                            },
                            refresh_warning_code=refresh_warning_code,
                        )
                    snapshot_state: CodeMapIndexState
                    if not index_inventory.canonical_schema_valid(connection):
                        verified, snapshot_state = None, "invalid"
                    elif metadata(connection, "schema_version") != SCHEMA_VERSION:
                        verified, snapshot_state = None, "invalid"
                    elif (
                        operation == "doctor"
                        and metadata(connection, "index_version") != index_inventory.INDEX_VERSION
                    ):
                        verified, snapshot_state = None, "stale"
                    elif certificate is not None:
                        verified, snapshot_state = (
                            {"corpus_hash": certificate.corpus_hash},
                            "current",
                        )
                    elif operation == "doctor":
                        verified, snapshot_state = (
                            {"corpus_hash": metadata(connection, "corpus_hash") or ""},
                            "stale",
                        )
                    else:
                        verified, snapshot_state = code_map_currentness.current_in_snapshot(
                            connection,
                            digest=revision if revision_kind == "corpus" else None,
                            version=index_inventory.INDEX_VERSION,
                            root=workspace.root.resolve(),
                            git_fingerprint=revision if revision_kind == "worktree" else None,
                            check=deadline.require_remaining,
                        )
                    if verified is None:
                        index_fingerprint, index_state, stale_diagnostic = (
                            code_map_currentness.stale_index_diagnostic(
                                workspace, database, request=request
                            )
                        )
                        index_state = snapshot_state
                        if index_state == "invalid":
                            stale_diagnostic = {
                                "status": "stale",
                                "database_state": "invalid",
                                "refresh_required": True,
                            }
                        if queued is None and refresh == "auto":
                            queued, refresh_warning_code = (
                                code_map_currentness.try_enqueue_code_map_refresh(
                                    workspace,
                                    force=False,
                                    bypass_debounce=index_state == "invalid",
                                    enqueue_refresh=enqueue_refresh,
                                )
                            )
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
                    deadline.require_remaining()
                    raw_result = execute_query(
                        connection,
                        workspace,
                        operation=operation,
                        selector=selector,
                        selector_to=selector_to,
                        depth=depth,
                        limit=limit,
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
                        progress_handler=deadline.progress,
                        progress_opcodes=QUERY_PROGRESS_OPCODES,
                        deadline_exceeded=lambda: deadline.expired,
                    )
                    if (
                        operation == "inspect"
                        and stale_diagnostic.get("database_state") == "unchecked_source"
                    ):
                        raw_result["symbol_status"] = "stale_candidate"
                        raw_result["relationships_status"] = "stale"
                        raw_result["refresh_required"] = True
                    if operation == "doctor":
                        path_diagnostic = as_json_dict(
                            changed_source_path_diagnostic(
                                connection,
                                workspace,
                                mode=mode,
                                limit=limit,
                                check=deadline.require_remaining,
                            )
                        )
                        for key, value in path_diagnostic.items():
                            raw_result[key] = value
                    deadline.require_remaining()
                    source_stale = (
                        operation == "inspect" and raw_result.get("refresh_required") is True
                    )
                    if source_stale:
                        index_current, index_state = False, "stale"
                        source_capture_stale = raw_result.get("source_status") in {
                            "source_changed",
                            "source_unavailable",
                        }
                        source_changed = source_capture_stale
                        if queued is None and refresh == "auto":
                            queued, refresh_warning_code = (
                                code_map_currentness.try_enqueue_code_map_refresh(
                                    workspace,
                                    force=False,
                                    bypass_debounce=False,
                                    enqueue_refresh=enqueue_refresh,
                                )
                            )
                            deadline.require_remaining()
                    status = as_json_dict(index_queries.status(connection))
                    deadline.require_remaining()
                    source_changed = source_changed or (
                        operation != "doctor"
                        and source_revision is not None
                        and code_map_currentness.source_revision(
                            workspace.root, database, check=deadline.require_remaining
                        )
                        != source_revision
                    )
                    if (
                        certificate is not None
                        and code_map_verification.database_generation_for_workspace(workspace)
                        != certificate.database_generation
                    ):
                        source_changed = True
                    deadline.require_remaining()
            finally:
                connection.set_progress_handler(None, 0)
                request.unbind(connection)
    except (OSError, LocalEvidenceUnavailableError) as error:
        unavailable = (
            error
            if isinstance(error, LocalEvidenceUnavailableError)
            else LocalEvidenceUnavailableError("Unable to capture Code Map freshness")
        )
        return code_map_currentness.freshness_unavailable_result(
            workspace, operation=operation, database=database, error=unavailable, deadline=deadline
        )
    except sqlite3.Error as error:
        if deadline.progress():
            raise LocalEvidenceQueryTimeoutError() from error
        index_state, stale_diagnostic = (
            "invalid",
            {"status": "stale", "database_state": "invalid", "refresh_required": True},
        )
        if queued is None and refresh == "auto":
            queued, refresh_warning_code = code_map_currentness.try_enqueue_code_map_refresh(
                workspace, force=False, bypass_debounce=True, enqueue_refresh=enqueue_refresh
            )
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
            index_state="invalid",
            index_fingerprint=index_fingerprint,
            result_available=False,
            operation=operation,
            result=stale_diagnostic,
            refresh_warning_code=refresh_warning_code
            or code_map_currentness.refresh_warning_code(error),
        )
    if source_changed:
        index_state = "stale"
        stale_diagnostic = {
            "status": "stale",
            "database_state": "stale" if source_capture_stale else "source_changed",
            "refresh_required": True,
        }
        result = raw_result if source_capture_stale else stale_diagnostic
        if queued is None and refresh == "auto":
            queued, refresh_warning_code = code_map_currentness.try_enqueue_code_map_refresh(
                workspace, force=False, bypass_debounce=False, enqueue_refresh=enqueue_refresh
            )
            deadline.require_remaining()
        if queued is not None:
            return code_map_currentness.pending_result(
                workspace,
                operation=operation,
                queued=queued,
                index_state=index_state,
                index_fingerprint=str(status.get("corpus_hash") or ""),
                result_available=False,
                result=result,
            )
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state="stale",
            index_fingerprint=str(status.get("corpus_hash") or ""),
            result_available=False,
            operation=operation,
            result=result,
            refresh_warning_code=refresh_warning_code,
        )
    deadline.require_remaining()
    validate_result_bounds(raw_result, limit=limit)
    deadline.require_remaining()
    result = budget_code_map_result(raw_result, item_limit=limit)
    deadline.require_remaining()
    index_fingerprint = str(status.get("corpus_hash") or index_fingerprint)
    if queued is not None:
        return code_map_currentness.pending_result(
            workspace,
            operation=operation,
            queued=queued,
            index_state=index_state,
            index_fingerprint=index_fingerprint,
            result_available=True,
            result=result,
        )
    if operation == "doctor":
        return CodeMapDoctorUncheckedResult(
            workspace_id=workspace.workspace_id,
            index_fingerprint=index_fingerprint,
            result=result,
        )
    if not index_current:
        return CodeMapStaleResult(
            workspace_id=workspace.workspace_id,
            index_state="stale",
            index_fingerprint=index_fingerprint,
            result_available=True,
            operation=operation,
            result=result,
            evidence_currentness=(
                "unchecked_source"
                if stale_diagnostic.get("database_state") == "unchecked_source"
                else None
            ),
            refresh_warning_code=refresh_warning_code,
        )
    return CodeMapQueryResult(
        workspace_id=workspace.workspace_id,
        index_fingerprint=str(status.get("corpus_hash") or ""),
        refreshed=False,
        operation=operation,
        result=result,
        refresh_warning_code=refresh_warning_code,
    )
