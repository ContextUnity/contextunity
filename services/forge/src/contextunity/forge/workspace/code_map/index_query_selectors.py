from __future__ import annotations

import sqlite3
from pathlib import PurePosixPath

from ..constants import MAX_QUERY_SELECTOR_CHARS
from ..exceptions import LocalEvidenceInvalidArgumentError
from .index_query_relations import nodes_by_id as _nodes_by_id
from .index_types import JsonObject

MAX_SELECTOR_CANDIDATES = 16


def resolve_selector(connection: sqlite3.Connection, selector: str) -> list[str]:
    if ":" not in selector:
        rows = connection.execute(
            "SELECT id FROM nodes WHERE name = ? OR qualname = ? ORDER BY path, line",
            (selector, selector),
        ).fetchall()
        return [str(row[0]) for row in rows]
    kind, value = selector.split(":", 1)
    if kind == "file":
        path = PurePosixPath(value)
        if not value or path.is_absolute() or ".." in path.parts:
            return []
        rows = connection.execute(
            "SELECT id FROM nodes WHERE kind = 'module' AND path = ? ORDER BY path, line",
            (path.as_posix(),),
        ).fetchall()
    elif kind == "handler":
        rows = connection.execute(
            "SELECT DISTINCT n.id FROM nodes n JOIN edge_relations e ON e.dst = n.id "
            "WHERE e.kind = 'handles' AND (n.name = ? OR n.qualname = ?)",
            (value, value),
        ).fetchall()
    elif kind == "rpc":
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = connection.execute(
            "SELECT id FROM nodes WHERE kind = 'rpc' "
            "AND (name = ? OR qualname = ? OR qualname LIKE ? ESCAPE '\\') "
            "ORDER BY path, line",
            (value, value, f"%.{escaped}"),
        ).fetchall()
    else:
        actual = {
            "class": "class",
            "component": "component",
            "config": "config",
            "declaration": "declaration",
            "entrypoint": "entrypoint",
            "function": "function",
            "message": "message",
            "module": "module",
            "permission": "permission",
            "rpc": "rpc",
            "service": "service",
            "test": "test",
        }.get(kind)
        if not actual:
            return []
        if actual == "function":
            rows = connection.execute(
                "SELECT id FROM nodes WHERE kind IN ('function', 'test') "
                "AND (name = ? OR qualname = ?)",
                (value, value),
            ).fetchall()
        elif actual == "rpc":
            if "." not in value:
                rows = connection.execute(
                    "SELECT id FROM nodes WHERE kind = 'rpc' AND (name = ? OR qualname = ?) "
                    "ORDER BY path, line, id",
                    (value, value),
                ).fetchall()
            elif value.count(".") == 1:
                rows = connection.execute(
                    "SELECT id FROM nodes WHERE kind = 'rpc' "
                    "AND (qualname = ? OR substr(qualname, -?) = ?) "
                    "ORDER BY path, line, id",
                    (value, len(value) + 1, f".{value}"),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT id FROM nodes WHERE kind = 'rpc' AND qualname = ? "
                    "ORDER BY path, line, id",
                    (value,),
                ).fetchall()
        else:
            rows = connection.execute(
                "SELECT id FROM nodes WHERE kind = ? AND (name = ? OR qualname = ?)",
                (actual, value, value),
            ).fetchall()
    return [str(row[0]) for row in rows]


def literal_query_terms(term: str) -> tuple[str, ...]:
    """Normalize bounded literal terms before using them in a database query."""
    if len(term) > MAX_QUERY_SELECTOR_CHARS:
        raise LocalEvidenceInvalidArgumentError(
            f"query terms must be at most {MAX_QUERY_SELECTOR_CHARS} characters"
        )
    terms = tuple(dict.fromkeys(part for part in term.split() if part))
    if not terms:
        raise LocalEvidenceInvalidArgumentError("query requires at least one non-empty term")
    return terms


def literal_like_pattern(term: str) -> str:
    """Treat an accepted discovery term as literal text rather than LIKE syntax."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def resolve_one(
    connection: sqlite3.Connection,
    selector: str,
    *,
    candidate_limit: int = MAX_SELECTOR_CANDIDATES,
) -> tuple[JsonObject, set[str]]:
    """Resolve one traversal selector, exposing bounded ambiguity without guessing."""
    resolved = resolve_selector(connection, selector)
    if not resolved:
        return {"status": "not_found", "selector": selector, "candidates": []}, set()
    if len(resolved) > 1:
        candidate_ids = set(resolved[: min(MAX_SELECTOR_CANDIDATES, candidate_limit)])
        return (
            {
                "status": "ambiguous",
                "selector": selector,
                "candidate_count": len(resolved),
                "candidates": _nodes_by_id(connection, candidate_ids),
            },
            set(),
        )
    node_id = resolved[0]
    traversal_ids = {node_id}
    projection_truncated = False
    if selector.startswith("file:"):
        symbol_limit = max(0, candidate_limit - 1)
        contained = connection.execute(
            "SELECT e.dst FROM edge_relations e JOIN nodes n ON n.id = e.dst "
            "WHERE e.src = ? AND e.kind = 'defines' "
            "ORDER BY n.line, n.kind, n.id LIMIT ?",
            (node_id, symbol_limit + 1),
        ).fetchall()
        projection_truncated = len(contained) > symbol_limit
        traversal_ids.update(str(row[0]) for row in contained[:symbol_limit])
    return (
        {
            "status": "resolved",
            "selector": selector,
            "candidates": _nodes_by_id(connection, {node_id}),
            "projection_truncated": projection_truncated,
        },
        traversal_ids,
    )
