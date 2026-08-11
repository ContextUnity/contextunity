"""Validated dispatch for bounded Code Map read operations."""
# pyright: reportPrivateUsage=false

from __future__ import annotations

import sqlite3
from typing import Literal

from contextunity.core.types import JsonArray, JsonDict

from contextunity.forge.workspace.code_map import index_queries

from .code_map_response import as_json_dict
from .constants import MAX_QUERY_SELECTOR_CHARS
from .exceptions import LocalEvidenceInvalidArgumentError
from .identity import LocalWorkspace

CodeMapProfile = Literal["runtime", "contract", "security", "config", "tests", "release"]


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
) -> None:
    """Reject parameters that are not meaningful for the selected operation."""
    selector_operations = {"explain", "impact", "neighbors", "path", "query", "slice"}
    traversal_operations = {"diff-impact", "explain", "impact", "neighbors", "path"}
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
    if profile is not None and operation not in {"diff-impact", "explain", "impact", "path"}:
        raise LocalEvidenceInvalidArgumentError(
            "profile is only valid for diff-impact, explain, impact, or path queries"
        )
    if with_rationale is not None and operation != "query":
        raise LocalEvidenceInvalidArgumentError("with_rationale is only valid for query operations")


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
) -> JsonDict:
    """Dispatch one validated operation against an open read connection."""
    if operation == "doctor":
        return as_json_dict(index_queries.doctor(connection, limit=limit))
    if operation == "unwired":
        return as_json_dict(index_queries.unwired(connection, limit=limit))
    if operation == "query":
        return as_json_dict(
            index_queries.query(
                connection,
                require_selector(operation, selector),
                with_rationale,
                limit=limit,
            )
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
        from .checkpoint_admission import collect_checkpoint_selection
        from .checkpoint_support import _is_source_path

        selection = collect_checkpoint_selection(
            workspace,
            expected=set(),
            include_untracked=True,
        )
        result = as_json_dict(
            index_queries.diff_impact(
                connection,
                [path for path in selection.selected_paths if _is_source_path(path)],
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


__all__ = ["CodeMapProfile", "execute_query", "require_selector", "validate_query_parameters"]
