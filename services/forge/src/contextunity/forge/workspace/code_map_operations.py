"""Validated dispatch for bounded Code Map read operations."""
# pyright: reportPrivateUsage=false

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Literal

from contextunity.core.types import JsonArray, JsonDict

from contextunity.forge.workspace.code_map import index_queries

from .code_map_analysis import analyze_graph
from .code_map_inspection import attach_source
from .code_map_overview import architecture_overview, validate_overview_scope
from .code_map_request import collect_changed_set, is_code_map_source_path
from .code_map_response import as_json_dict
from .constants import MAX_QUERY_SELECTOR_CHARS
from .exceptions import LocalEvidenceInvalidArgumentError
from .identity import LocalWorkspace

CodeMapProfile = Literal["runtime", "contract", "security", "config", "tests", "release"]
DoctorMode = Literal["summary", "candidates", "audit"]


def require_selector(operation: str, selector: str | None) -> str:
    """Require a bounded selector only for operations that need one."""
    if selector is None or not selector.strip() or len(selector) > MAX_QUERY_SELECTOR_CHARS:
        raise LocalEvidenceInvalidArgumentError(
            f"{operation} requires a selector up to {MAX_QUERY_SELECTOR_CHARS} characters"
        )
    return selector.strip()


def validate_query_parameters(
    *,
    operation: str,
    selector: str | None,
    selector_to: str | None,
    depth: int | None,
    direction: str | None,
    view: str | None,
    profile: str | None,
    with_rationale: bool | None,
    query_text: str | None = None,
    match_mode: str = "all",
    component: str | None = None,
    path_prefix: str | None = None,
    source_class: str | None = None,
    cursor: str | None = None,
    analysis_sql: str | None = None,
    mode: DoctorMode | None = None,
) -> None:
    """Reject parameters that are not meaningful for the selected operation."""
    selector_operations = {"explain", "impact", "inspect", "neighbors", "path", "query", "slice"}
    traversal_operations = {"diff-impact", "explain", "impact", "inspect", "neighbors", "path"}
    if operation in selector_operations:
        require_selector(operation, selector)
    elif selector is not None:
        raise LocalEvidenceInvalidArgumentError(f"{operation} does not accept selector")
    if operation == "path":
        require_selector(operation, selector_to)
    elif selector_to is not None:
        raise LocalEvidenceInvalidArgumentError("selector_to is only valid for path queries")
    if depth is not None and operation not in traversal_operations:
        raise LocalEvidenceInvalidArgumentError(f"depth is not valid for {operation}")
    if direction is not None and operation != "neighbors":
        raise LocalEvidenceInvalidArgumentError("direction is only valid for neighbors queries")
    if view is not None and operation != "impact":
        raise LocalEvidenceInvalidArgumentError("view is only valid for impact queries")
    if profile is not None and operation not in {
        "diff-impact",
        "explain",
        "impact",
        "overview",
        "path",
    }:
        raise LocalEvidenceInvalidArgumentError(
            "profile is only valid for diff-impact, explain, impact, overview, or path queries"
        )
    if with_rationale is not None and operation != "query":
        raise LocalEvidenceInvalidArgumentError("with_rationale is only valid for query operations")
    if operation == "discover":
        if selector is not None or selector_to is not None or depth is not None:
            raise LocalEvidenceInvalidArgumentError("discover accepts only discovery filters")
        if query_text is None:
            raise LocalEvidenceInvalidArgumentError("discover requires query_text")
    elif query_text is not None:
        raise LocalEvidenceInvalidArgumentError("query_text is only valid for discover")
    scoped_fields = {
        "match_mode": match_mode != "all",
        "component": component is not None,
        "path_prefix": path_prefix is not None,
        "source_class": source_class not in {None, "any"},
        "cursor": cursor is not None,
    }
    if operation == "overview":
        validate_overview_scope(
            component=component,
            path_prefix=path_prefix,
            source_class=source_class,
        )
        invalid = [name for name in ("match_mode", "cursor") if scoped_fields[name]]
        if invalid:
            raise LocalEvidenceInvalidArgumentError(
                f"{', '.join(invalid)} is only valid for discover"
            )
    elif operation != "discover":
        invalid = [name for name, supplied in scoped_fields.items() if supplied]
        if invalid:
            raise LocalEvidenceInvalidArgumentError(
                f"{', '.join(invalid)} is only valid for discover"
            )
    if operation == "analyze":
        if analysis_sql is None:
            raise LocalEvidenceInvalidArgumentError("analyze requires analysis_sql")
    elif analysis_sql is not None:
        raise LocalEvidenceInvalidArgumentError("analysis_sql is only valid for analyze")
    if mode is not None and operation != "doctor":
        raise LocalEvidenceInvalidArgumentError("mode is only valid for doctor")


def execute_query(
    connection: sqlite3.Connection,
    workspace: LocalWorkspace,
    *,
    operation: str,
    selector: str | None,
    selector_to: str | None,
    depth: int,
    limit: int,
    direction: Literal["both", "in", "out"],
    view: Literal["full", "paths-only", "summary"],
    profile: CodeMapProfile,
    with_rationale: bool,
    query_text: str | None = None,
    match_mode: str = "all",
    component: str | None = None,
    path_prefix: str | None = None,
    source_class: str | None = None,
    cursor: str | None = None,
    analysis_sql: str | None = None,
    mode: DoctorMode = "summary",
    progress_handler: Callable[[], int] | None = None,
    progress_opcodes: int = 1_000,
    deadline_exceeded: Callable[[], bool] | None = None,
) -> JsonDict:
    """Dispatch one validated operation against an open read connection."""
    if operation == "doctor":
        return as_json_dict(index_queries.doctor(connection, limit=limit, detail=mode == "audit"))
    if operation == "unwired":
        return as_json_dict(index_queries.unwired(connection, limit=limit))
    if operation == "discover":
        return as_json_dict(
            index_queries.discover(
                connection,
                query_text=query_text or "",
                match_mode=match_mode,
                component=component,
                path_prefix=path_prefix,
                source_class=source_class,
                cursor=cursor,
                limit=limit,
            )
        )
    if operation == "overview":
        return as_json_dict(
            architecture_overview(
                connection,
                component=component,
                path_prefix=path_prefix,
                source_class=source_class,
                profile=profile,
                limit=limit,
            )
        )
    if operation == "analyze":
        return as_json_dict(
            analyze_graph(
                connection,
                analysis_sql or "",
                limit=limit,
                progress_handler=progress_handler,
                progress_opcodes=progress_opcodes,
                deadline_exceeded=deadline_exceeded,
            )
        )
    if operation == "query":
        return as_json_dict(
            index_queries.query(
                connection,
                require_selector(operation, selector),
                with_rationale,
                limit=limit,
            )
        )
    if operation == "inspect":
        return attach_source(
            connection,
            workspace,
            as_json_dict(
                index_queries.inspect_symbol(
                    connection,
                    require_selector(operation, selector),
                    limit=limit,
                )
            ),
            context_lines=depth,
        )
    if operation == "path":
        return as_json_dict(
            index_queries.find_path(
                connection,
                require_selector(operation, selector),
                require_selector(operation, selector_to),
                depth,
                limit,
                profile,
            )
        )
    if operation == "neighbors":
        return as_json_dict(
            index_queries.neighbors(
                connection,
                require_selector(operation, selector),
                direction,
                depth,
                limit,
                profile,
            )
        )
    if operation == "impact":
        return as_json_dict(
            index_queries.impact(
                connection,
                require_selector(operation, selector),
                depth,
                limit,
                view,
                profile,
            )
        )
    if operation == "explain":
        return as_json_dict(
            index_queries.explain(
                connection,
                require_selector(operation, selector),
                depth=depth,
                limit=limit,
                profile=profile,
            )
        )
    if operation == "diff-impact":
        selection = collect_changed_set(
            workspace,
            expected=set(),
            include_untracked=True,
        )
        result = as_json_dict(
            index_queries.diff_impact(
                connection,
                [path for path in selection.selected_paths if is_code_map_source_path(path)],
                depth=depth,
                limit=limit,
                profile=profile,
            )
        )
        result["changed_set_fingerprint"] = selection.changed_set_fingerprint
        unowned_paths: JsonArray = []
        unowned_paths.extend(selection.unowned_paths[:limit])
        result["unowned_paths"] = unowned_paths
        return result
    if operation == "slice":
        return as_json_dict(
            index_queries.slice_evidence(
                connection,
                require_selector(operation, selector),
                limit=limit,
            )
        )
    raise LocalEvidenceInvalidArgumentError(f"Unsupported Code Map operation: {operation}")


__all__ = [
    "CodeMapProfile",
    "DoctorMode",
    "execute_query",
    "require_selector",
    "validate_query_parameters",
]
