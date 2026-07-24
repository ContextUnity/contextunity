# pyright: reportPrivateUsage=false
"""Durable Code Map request and bounded query ownership."""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Annotated, Literal

from contextunity.core.types import JsonDict
from pydantic import Field

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, EnqueueResult
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.refresh_job import desired_code_map_revision

from .code_map_response import _as_json_dict, _budget_code_map_result, _validate_result_bounds
from .constants import _MAX_QUERY_DEPTH, _MAX_QUERY_LIMIT
from .contracts import CodeMapQueryResult, CodeMapRefreshRequest
from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceStaleError
from .identity import LocalWorkspace
from .runtime import _workspace


def _index_database(workspace: LocalWorkspace) -> Path:
    """Return the disposable, user-cache SQLite database for one worktree."""
    return workspace.cache_dir / "code-map.sqlite"


def _index_current(workspace: LocalWorkspace, database: Path) -> bool:
    """Check source/index freshness without rebuilding the database."""
    if not database.is_file():
        return False
    return index_builder.is_current(workspace.root, database)


def _enqueue_code_map_refresh(workspace: LocalWorkspace, *, force: bool = False) -> EnqueueResult:
    """Durably coalesce normal refreshes while giving forced rebuilds unique identity."""
    desired_revision = desired_code_map_revision(workspace.root)
    revision = f"{desired_revision}:force:{uuid.uuid4().hex}" if force else desired_revision
    payload: JsonDict = {"force": True, "desired_revision": desired_revision} if force else {}
    return open_job_repository(workspace).enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload=payload,
    )


def code_map_build(
    force: Annotated[
        bool, Field(description="Queue a unique rebuild even when the current revision is indexed.")
    ] = False,
) -> CodeMapRefreshRequest:
    """Durably enqueue a Code Map refresh without building on the request path."""
    workspace = _workspace()
    queued = _enqueue_code_map_refresh(workspace, force=force)
    return CodeMapRefreshRequest(
        job_id=queued["job_id"],
        workspace_id=workspace.workspace_id,
        revision=queued["revision"],
        state=queued["state"],
    )


def _require_selector(operation: str, selector: str | None) -> str:
    """Require a bounded selector only for operations that need one."""
    if selector is None or not selector.strip() or len(selector) > 512:
        raise LocalEvidenceInvalidArgumentError(
            f"{operation} requires a selector up to 512 characters"
        )
    return selector.strip()


def _validate_query_parameters(
    *,
    operation: str,
    selector: str | None,
    selector_to: str | None,
    depth: int | None,
    direction: str | None,
    view: str | None,
    profile: str | None,
    with_rationale: bool | None,
) -> None:
    selector_operations = {"explain", "impact", "neighbors", "path", "query", "slice"}
    traversal_operations = {"diff-impact", "explain", "impact", "neighbors", "path"}
    if operation in selector_operations:
        _require_selector(operation, selector)
    elif selector is not None:
        raise LocalEvidenceInvalidArgumentError(f"{operation} does not accept selector")
    if operation == "path":
        _require_selector(operation, selector_to)
    elif selector_to is not None:
        raise LocalEvidenceInvalidArgumentError("selector_to is only valid for path queries")
    if depth is not None and operation not in traversal_operations:
        raise LocalEvidenceInvalidArgumentError(f"depth is not valid for {operation}")
    if direction is not None and operation != "neighbors":
        raise LocalEvidenceInvalidArgumentError("direction is only valid for neighbors queries")
    if view is not None and operation != "impact":
        raise LocalEvidenceInvalidArgumentError("view is only valid for impact queries")
    if profile is not None and operation not in {"diff-impact", "explain", "impact", "path"}:
        raise LocalEvidenceInvalidArgumentError(
            "profile is only valid for diff-impact, explain, impact, or path queries"
        )
    if with_rationale is not None and operation != "query":
        raise LocalEvidenceInvalidArgumentError("with_rationale is only valid for query operations")


def _query_result(
    workspace: LocalWorkspace,
    *,
    operation: Literal[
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
    selector: str | None,
    selector_to: str | None,
    depth: int | None,
    limit: int,
    direction: Literal["both", "in", "out"] | None,
    view: Literal["full", "paths-only", "summary"] | None,
    profile: Literal["runtime", "contract", "security", "config", "tests", "release"] | None,
    with_rationale: bool | None,
    refresh: Literal["auto", "force", "never"],
) -> CodeMapQueryResult:
    """Dispatch one closed, bounded query against a current local graph."""
    if depth is not None and (depth < 1 or depth > _MAX_QUERY_DEPTH):
        raise LocalEvidenceInvalidArgumentError(f"depth must be between 1 and {_MAX_QUERY_DEPTH}")
    if limit < 1 or limit > _MAX_QUERY_LIMIT:
        raise LocalEvidenceInvalidArgumentError(f"limit must be between 1 and {_MAX_QUERY_LIMIT}")
    _validate_query_parameters(
        operation=operation,
        selector=selector,
        selector_to=selector_to,
        depth=depth,
        direction=direction,
        view=view,
        profile=profile,
        with_rationale=with_rationale,
    )
    effective_depth = 3 if depth is None else depth
    effective_direction: Literal["both", "in", "out"] = direction or "both"
    effective_view: Literal["full", "paths-only", "summary"] = view or "summary"
    effective_profile = profile or ("release" if operation == "diff-impact" else "runtime")
    effective_rationale = bool(with_rationale)

    database = _index_database(workspace)
    refreshed = False
    if refresh == "force":
        queued = _enqueue_code_map_refresh(workspace, force=True)
        raise LocalEvidenceStaleError(
            "Code Map durable refresh is queued",
            job_id=queued["job_id"],
            effective_revision=queued["revision"],
            state=queued["state"],
            subscription_tool="subscribe_workspace_job",
        )
    if not _index_current(workspace, database):
        if refresh == "auto":
            queued = _enqueue_code_map_refresh(workspace)
            raise LocalEvidenceStaleError(
                "Code Map index is stale; a durable refresh is queued",
                job_id=queued["job_id"],
                effective_revision=queued["revision"],
                state=queued["state"],
                subscription_tool="subscribe_workspace_job",
            )
        raise LocalEvidenceStaleError()

    with sqlite3.connect(database) as connection:
        if operation == "doctor":
            raw = index_queries.doctor(connection, limit=limit)
        elif operation == "unwired":
            raw = index_queries.unwired(connection, limit=limit)
        elif operation == "query":
            raw = index_queries.query(
                connection,
                _require_selector(operation, selector),
                effective_rationale,
                limit=limit,
            )
        elif operation == "path":
            raw = index_queries.find_path(
                connection,
                _require_selector(operation, selector),
                _require_selector(operation, selector_to),
                effective_depth,
                limit,
                effective_profile,
            )
        elif operation == "neighbors":
            raw = index_queries.neighbors(
                connection,
                _require_selector(operation, selector),
                effective_direction,
                effective_depth,
                limit,
            )
        elif operation == "impact":
            raw = index_queries.impact(
                connection,
                _require_selector(operation, selector),
                effective_depth,
                limit,
                effective_view,
                effective_profile,
            )
        elif operation == "explain":
            raw = index_queries.explain(
                connection,
                _require_selector(operation, selector),
                depth=effective_depth,
                limit=limit,
                profile=effective_profile,
            )
        elif operation == "diff-impact":
            from .checkpoint_admission import collect_checkpoint_selection
            from .checkpoint_support import _is_source_path

            selection = collect_checkpoint_selection(
                workspace,
                expected=set(),
                include_untracked=True,
            )
            raw = index_queries.diff_impact(
                connection,
                [path for path in selection.selected_paths if _is_source_path(path)],
                depth=effective_depth,
                limit=limit,
                profile=effective_profile,
            )
            raw["changed_set_fingerprint"] = selection.changed_set_fingerprint
            raw["unowned_paths"] = selection.unowned_paths[:limit]
        else:
            raw = index_queries.slice_evidence(
                connection,
                _require_selector(operation, selector),
                limit=limit,
            )
        status = _as_json_dict(index_queries.status(connection))

    raw_result = _as_json_dict(raw)
    _validate_result_bounds(raw_result, limit=limit)
    result = _budget_code_map_result(raw_result, item_limit=limit)
    return CodeMapQueryResult(
        workspace_id=workspace.workspace_id,
        index_fingerprint=str(status.get("corpus_hash") or ""),
        refreshed=refreshed,
        operation=operation,
        result=result,
    )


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
        Field(description="Reuse/rebuild policy for the local index; default auto."),
    ] = "auto",
) -> CodeMapQueryResult:
    """Query the local Code Map through a closed operation contract."""
    return _query_result(
        _workspace(),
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
