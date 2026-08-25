from __future__ import annotations

import sqlite3
from pathlib import PurePosixPath

from ..constants import MAX_QUERY_SELECTOR_CHARS
from ..exceptions import LocalEvidenceInvalidArgumentError
from .index_query_relations import nodes_by_id as _nodes_by_id
from .index_types import JsonObject

MAX_SELECTOR_CANDIDATES = 16


def resolve_selector(
    connection: sqlite3.Connection,
    selector: str,
) -> list[str]:
    """Return the bounded selector projection retained for compatibility callers."""
    candidates, _ = _resolve_selector(
        connection, selector, candidate_limit=MAX_SELECTOR_CANDIDATES
    )
    return candidates[:MAX_SELECTOR_CANDIDATES]


def _resolve_selector(
    connection: sqlite3.Connection,
    selector: str,
    *,
    candidate_limit: int,
) -> tuple[list[str], int]:
    """Return bounded selector candidates and their exact total count."""
    limit = min(MAX_SELECTOR_CANDIDATES, max(0, candidate_limit))
    if ":" not in selector:
        return _selector_candidates(
            connection,
            "SELECT id, path, line FROM nodes WHERE name = ? OR qualname = ?",
            (selector, selector),
            limit,
        )
    kind, value = selector.split(":", 1)
    if kind == "file":
        path = PurePosixPath(value)
        if not value or path.is_absolute() or ".." in path.parts:
            return [], 0
        return _selector_candidates(
            connection,
            "SELECT id, path, line FROM nodes WHERE kind = 'module' AND path = ?",
            (path.as_posix(),),
            limit,
        )
    elif kind == "handler":
        return _selector_candidates(
            connection,
            "SELECT DISTINCT n.id, n.path, n.line FROM nodes n "
            "JOIN edge_relations e ON e.dst = n.id "
            "WHERE e.kind = 'handles' AND (n.name = ? OR n.qualname = ?)",
            (value, value),
            limit,
        )
    elif kind == "rpc":
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return _selector_candidates(
            connection,
            "SELECT id, path, line FROM nodes WHERE kind = 'rpc' "
            "AND (name = ? OR qualname = ? OR qualname LIKE ? ESCAPE '\\')",
            (value, value, f"%.{escaped}"),
            limit,
        )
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
            return [], 0
        if actual == "function":
            return _selector_candidates(
                connection,
                "SELECT id, path, line FROM nodes WHERE kind IN ('function', 'test') "
                "AND (name = ? OR qualname = ?)",
                (value, value),
                limit,
            )
        elif actual == "rpc":
            if "." not in value:
                return _selector_candidates(
                    connection,
                    "SELECT id, path, line FROM nodes WHERE kind = 'rpc' "
                    "AND (name = ? OR qualname = ?)",
                    (value, value),
                    limit,
                )
            elif value.count(".") == 1:
                return _selector_candidates(
                    connection,
                    "SELECT id, path, line FROM nodes WHERE kind = 'rpc' "
                    "AND (qualname = ? OR substr(qualname, -?) = ?)",
                    (value, len(value) + 1, f".{value}"),
                    limit,
                )
            else:
                return _selector_candidates(
                    connection,
                    "SELECT id, path, line FROM nodes WHERE kind = 'rpc' AND qualname = ?",
                    (value,),
                    limit,
                )
        else:
            return _selector_candidates(
                connection,
                "SELECT id, path, line FROM nodes WHERE kind = ? AND (name = ? OR qualname = ?)",
                (actual, value, value),
                limit,
            )


def _selector_candidates(
    connection: sqlite3.Connection,
    query: str,
    params: tuple[object, ...],
    candidate_limit: int,
) -> tuple[list[str], int]:
    """Bound candidate rows while retaining an exact ambiguity count."""
    rows = connection.execute(
        "SELECT candidates.id FROM ("
        f"{query}"
        ") AS candidates ORDER BY candidates.path, candidates.line, candidates.id LIMIT ?",
        (*params, candidate_limit + 1),
    ).fetchall()
    candidate_ids = [str(row[0]) for row in rows]
    if len(candidate_ids) <= candidate_limit:
        return candidate_ids, len(candidate_ids)
    count_row = connection.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()
    return candidate_ids, int(count_row[0])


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
    resolved, candidate_count = _resolve_selector(
        connection, selector, candidate_limit=candidate_limit
    )
    if not candidate_count:
        return {"status": "not_found", "selector": selector, "candidates": []}, set()
    if candidate_count > 1:
        candidate_ids = set(resolved[: min(MAX_SELECTOR_CANDIDATES, max(0, candidate_limit))])
        return (
            {
                "status": "ambiguous",
                "selector": selector,
                "candidate_count": candidate_count,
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
