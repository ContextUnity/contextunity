# ruff: noqa: E501
from __future__ import annotations

import json
import sqlite3
from collections import Counter, deque
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import TypedDict

from contextunity.core.types import is_object_dict, is_object_list

from ..constants import MAX_QUERY_SELECTOR_CHARS
from ..exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceInvariantError
from .index_builder import counts
from .index_model import metadata, row_dict
from .index_types import JsonObject, normalize_json, parse_json_object

MAX_GRAPH_NODES = 500
MAX_SELECTOR_CANDIDATES = 16
HUB_DEGREE_THRESHOLD = 100
_IMPACT_EDGE_PRIORITY = {
    "calls": 0,
    "calls_rpc": 1,
    "handles": 2,
    "tests": 3,
    "registers": 4,
    "reads_config": 5,
    "uses_permission": 6,
    "imports": 7,
    "request_type": 8,
    "response_type": 9,
    "belongs_to_service": 10,
    "defines": 11,
    "owns": 12,
    "contains": 13,
    "declares": 14,
}

_IMPACT_PROFILES = frozenset({"runtime", "contract", "security", "config", "tests", "release"})
_IMPACT_CATEGORY_EDGES = {
    "contract": frozenset(
        {"belongs_to_service", "calls_rpc", "handles", "request_type", "response_type"}
    ),
    "security": frozenset({"uses_permission"}),
    "config": frozenset({"reads_config"}),
    "tests": frozenset({"tests"}),
}
_IMPACT_CATEGORY_NODES = {
    "contract": frozenset({"message", "rpc", "service"}),
    "security": frozenset({"permission"}),
    "config": frozenset({"config"}),
    "tests": frozenset({"test"}),
}
_IMPACT_BOUNDARY_EDGE_KINDS = (
    _IMPACT_CATEGORY_EDGES["contract"]
    | _IMPACT_CATEGORY_EDGES["security"]
    | _IMPACT_CATEGORY_EDGES["config"]
)


class _ImpactLevel(TypedDict):
    depth: int
    nodes: list[JsonObject]


def _require_json_object(value: object, *, field: str) -> JsonObject:
    """Narrow one internal graph value before composing a public response."""
    if not is_object_dict(value):
        raise LocalEvidenceInvariantError(f"Code Map {field} must be an object")
    result: JsonObject = {}
    for key, item in value.items():
        try:
            result[key] = normalize_json(item)
        except TypeError as error:
            raise LocalEvidenceInvariantError(f"Code Map {field} is not JSON-compatible") from error
    return result


def _require_json_objects(value: object, *, field: str) -> list[JsonObject]:
    """Narrow one internal graph list before composing a public response."""
    if not is_object_list(value):
        raise LocalEvidenceInvariantError(f"Code Map {field} must be a list")
    return [_require_json_object(item, field=field) for item in value]


def _require_strings(value: object, *, field: str) -> list[str]:
    """Narrow a bounded response field that is contractually a string list."""
    if not is_object_list(value) or any(not isinstance(item, str) for item in value):
        raise LocalEvidenceInvariantError(f"Code Map {field} must be a string list")
    return [item for item in value if isinstance(item, str)]


def _marks(values: Iterable[object]) -> tuple[str, tuple[object, ...]]:
    items = tuple(values)
    return ",".join("?" for _ in items), items


def _nodes_by_id(connection: sqlite3.Connection, ids: set[str]) -> list[JsonObject]:
    if not ids:
        return []
    marks, values = _marks(sorted(ids))
    rows = connection.execute(
        f"SELECT * FROM nodes WHERE id IN ({marks}) ORDER BY path, line, kind",
        values,
    ).fetchall()
    return [row_dict(row) for row in rows]


def _edges_for_ids(
    connection: sqlite3.Connection,
    ids: set[str],
    direction: str = "both",
    row_limit: int | None = None,
) -> list[sqlite3.Row]:
    if not ids:
        return []
    marks, values = _marks(sorted(ids))
    if direction == "in":
        where, params = f"dst IN ({marks})", values
    elif direction == "out":
        where, params = f"src IN ({marks})", values
    else:
        where, params = f"src IN ({marks}) OR dst IN ({marks})", (*values, *values)
    limit_clause = ""
    if row_limit is not None:
        limit_clause = " LIMIT ?"
        params = (*params, row_limit)
    return connection.execute(
        "SELECT id, src, dst, kind, path, line, evidence, confidence FROM ("
        "SELECT edges.*, ROW_NUMBER() OVER ("
        "PARTITION BY src, dst, kind ORDER BY path, line, id"
        f") AS relation_rank FROM edges WHERE {where}"
        ") WHERE relation_rank = 1 "
        "ORDER BY CASE kind "
        "WHEN 'calls' THEN 0 WHEN 'calls_rpc' THEN 1 WHEN 'handles' THEN 2 "
        "WHEN 'tests' THEN 3 WHEN 'registers' THEN 4 WHEN 'reads_config' THEN 5 "
        "WHEN 'uses_permission' THEN 6 WHEN 'imports' THEN 7 ELSE 100 END, "
        f"path, line, id{limit_clause}",
        params,
    ).fetchall()


def _outgoing_impact_boundary_edges(
    connection: sqlite3.Connection,
    node_ids: set[str],
    *,
    limit: int,
) -> tuple[list[sqlite3.Row], bool]:
    """Return bounded boundary evidence owned by the selected graph nodes."""
    if not node_ids:
        return [], False
    node_marks, node_values = _marks(sorted(node_ids))
    kind_marks, kind_values = _marks(sorted(_IMPACT_BOUNDARY_EDGE_KINDS))
    rows = connection.execute(
        "SELECT id, src, dst, kind, path, line, evidence, confidence FROM ("
        "SELECT edges.*, ROW_NUMBER() OVER ("
        "PARTITION BY src, dst, kind ORDER BY path, line, id"
        ") AS relation_rank FROM edges "
        f"WHERE src IN ({node_marks}) AND kind IN ({kind_marks})"
        ") WHERE relation_rank = 1 "
        "ORDER BY CASE kind "
        "WHEN 'calls_rpc' THEN 1 WHEN 'handles' THEN 2 WHEN 'reads_config' THEN 5 "
        "WHEN 'uses_permission' THEN 6 ELSE 100 END, path, line, id LIMIT ?",
        (*node_values, *kind_values, limit + 1),
    ).fetchall()
    return rows[:limit], len(rows) > limit


def _high_degree_nodes(connection: sqlite3.Connection, node_ids: set[str]) -> set[str]:
    if not node_ids:
        return set()
    marks, values = _marks(sorted(node_ids))
    rows = connection.execute(
        f"SELECT node_id FROM ("
        f"SELECT src AS node_id FROM edges WHERE src IN ({marks}) "
        f"UNION ALL SELECT dst AS node_id FROM edges WHERE dst IN ({marks})"
        ") GROUP BY node_id HAVING count(*) >= ?",
        (*values, *values, HUB_DEGREE_THRESHOLD),
    ).fetchall()
    return {str(row[0]) for row in rows}


def _dedupe_relation_edges(edges: Iterable[sqlite3.Row]) -> list[sqlite3.Row]:
    """Keep one deterministic source pointer per semantic relationship."""
    unique: dict[tuple[str, str, str], sqlite3.Row] = {}
    for edge in sorted(edges, key=_impact_edge_sort_key):
        unique.setdefault((str(edge["src"]), str(edge["dst"]), str(edge["kind"])), edge)
    return list(unique.values())


def _impact_edge_sort_key(edge: sqlite3.Row) -> tuple[int, str, int, int]:
    return (
        _IMPACT_EDGE_PRIORITY.get(str(edge["kind"]), 100),
        str(edge["path"]),
        int(edge["line"]),
        int(edge["id"]),
    )


def _profile_edge_sort_key(
    edge: sqlite3.Row, profile: str | None
) -> tuple[int, int, str, int, int]:
    """Prefer profile boundary evidence only inside composed operations."""
    preferred = _IMPACT_CATEGORY_EDGES.get(profile or "", frozenset())
    return (0 if str(edge["kind"]) in preferred else 1, *_impact_edge_sort_key(edge))


def _source_paths(nodes: Iterable[JsonObject]) -> list[str]:
    return sorted(
        {str(node["path"]) for node in nodes if node["path"] and Path(str(node["path"])).suffix}
    )


def _impact_categories(nodes: list[JsonObject], edges: list[JsonObject]) -> set[str]:
    edge_kinds = {str(edge.get("kind", "")) for edge in edges}
    node_kinds = {str(node.get("kind", "")) for node in nodes}
    categories = {
        category for category, kinds in _IMPACT_CATEGORY_EDGES.items() if edge_kinds & kinds
    }
    categories.update(
        category for category, kinds in _IMPACT_CATEGORY_NODES.items() if node_kinds & kinds
    )
    if any(bool(node.get("is_test")) for node in nodes):
        categories.add("tests")
    return categories


def _visible_impact_categories(profile: str, categories: set[str]) -> set[str]:
    return categories if profile == "release" else categories & {profile}


def _impact_reasons(
    visible_categories: set[str], *, reached_depth: int, truncated: bool
) -> list[str]:
    reasons = (
        ["bounded traversal was truncated; blast radius may be incomplete"] if truncated else []
    )
    labels = {
        "security": "authorization or permission boundary is affected",
        "contract": "RPC or message contract boundary is affected",
        "config": "runtime configuration reader is affected",
        "tests": "test evidence is downstream of the selected symbol",
    }
    reasons.extend(labels[category] for category in labels if category in visible_categories)
    if reached_depth > 1:
        reasons.append(f"transitive downstream impact reaches depth {reached_depth}")
    return reasons


def _impact_risk_level(
    visible_categories: set[str], *, reached_depth: int, truncated: bool, node_count: int
) -> str:
    if truncated or visible_categories & {"security", "contract"}:
        return "high"
    if "config" in visible_categories or reached_depth > 1 or node_count > 1:
        return "medium"
    return "low"


def _impact_gates(
    profile: str,
    categories: set[str],
    visible_categories: set[str],
    *,
    truncated: bool,
) -> list[str]:
    gates = {"focused-tests"}
    gate_categories = {
        "tests": "affected-tests",
        "security": "authorization-fail-paths",
        "contract": "rpc-contract-parity",
        "config": "config-resolution",
    }
    for category, gate in gate_categories.items():
        if category in categories and (category == "tests" or category in visible_categories):
            gates.add(gate)
    if truncated:
        gates.add("widen-impact-query")
    if profile == "release":
        gates.add("release-gate")
    return sorted(gates)


def _impact_evidence(profile: str, edges: list[JsonObject], *, item_limit: int) -> list[JsonObject]:
    preferred_edge_kinds = _IMPACT_CATEGORY_EDGES.get(profile, frozenset())
    evidence_source = [edge for edge in edges if edge.get("kind") in preferred_edge_kinds] or edges
    return [
        {
            "kind": edge.get("kind", ""),
            "path": edge.get("path", ""),
            "line": edge.get("line", 0),
            "confidence": edge.get("confidence", ""),
            "evidence": edge.get("evidence", ""),
        }
        for edge in evidence_source[: min(12, item_limit)]
    ]


def _impact_analysis(
    *,
    profile: str,
    levels: list[_ImpactLevel],
    edges: list[JsonObject],
    reached_depth: int,
    truncated: bool,
    item_limit: int,
) -> JsonObject:
    """Project generic graph evidence through one deterministic ContextUnity risk lens."""
    nodes = [node for level in levels for node in level["nodes"]]
    categories = _impact_categories(nodes, edges)
    visible_categories = _visible_impact_categories(profile, categories)
    reasons = _impact_reasons(visible_categories, reached_depth=reached_depth, truncated=truncated)
    gates = _impact_gates(profile, categories, visible_categories, truncated=truncated)
    return {
        "profile": profile,
        "risk_level": _impact_risk_level(
            visible_categories,
            reached_depth=reached_depth,
            truncated=truncated,
            node_count=len(nodes),
        ),
        "reasons": reasons[:item_limit],
        "affected_categories": sorted(categories)[:item_limit],
        "recommended_gates": gates[:item_limit],
        "evidence": _impact_evidence(profile, edges, item_limit=item_limit),
        "caveats": [
            "Derived static graph evidence is a source pointer, not architecture authority."
        ][:item_limit],
    }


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
            "SELECT DISTINCT n.id FROM nodes n JOIN edges e ON e.dst = n.id "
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
                "SELECT id FROM nodes WHERE kind IN ('function', 'test') AND (name = ? OR qualname = ?)",
                (value, value),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT id FROM nodes WHERE kind = ? AND (name = ? OR qualname = ?)",
                (actual, value, value),
            ).fetchall()
    return [str(row[0]) for row in rows]


def _discovery_terms(term: str) -> tuple[str, ...]:
    """Normalize bounded literal terms before using them in a database query."""
    if len(term) > MAX_QUERY_SELECTOR_CHARS:
        raise LocalEvidenceInvalidArgumentError(
            f"query terms must be at most {MAX_QUERY_SELECTOR_CHARS} characters"
        )
    terms = tuple(dict.fromkeys(part for part in term.split() if part))
    if not terms:
        raise LocalEvidenceInvalidArgumentError("query requires at least one non-empty term")
    return terms


def _literal_like_pattern(term: str) -> str:
    """Treat an accepted discovery term as literal text rather than LIKE syntax."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _resolve_one(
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
            "SELECT e.dst FROM edges e JOIN nodes n ON n.id = e.dst "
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


def query(
    connection: sqlite3.Connection,
    term: str,
    with_rationale: bool = False,
    kind: str | None = None,
    limit: int = 80,
) -> JsonObject:
    """Return one coherent, deterministically bounded term-centered subgraph."""
    if limit < 1 or limit > MAX_GRAPH_NODES:
        raise LocalEvidenceInvalidArgumentError(
            f"query limit must be between 1 and {MAX_GRAPH_NODES}"
        )

    terms = _discovery_terms(term)
    connection.row_factory = sqlite3.Row
    where = " AND ".join("(name LIKE ? ESCAPE '\\' OR qualname LIKE ? ESCAPE '\\')" for _ in terms)
    params: tuple[object, ...] = tuple(
        pattern for term in terms for pattern in (_literal_like_pattern(term),) * 2
    )
    if kind:
        where += " AND kind = ?"
        params = (*params, kind)

    selected_limit = max(1, limit // 2)
    selected_probe = connection.execute(
        f"SELECT * FROM nodes WHERE {where} ORDER BY path, line, kind, id LIMIT ?",
        (*params, selected_limit + 1),
    ).fetchall()
    selected = selected_probe[:selected_limit]
    selected_ids = {str(row["id"]) for row in selected}
    truncated = len(selected_probe) > selected_limit

    candidate_limit = limit * 8
    candidate_edges = _edges_for_ids(connection, selected_ids, row_limit=candidate_limit + 1)
    if len(candidate_edges) > candidate_limit:
        truncated = True
    ordered_edges = _dedupe_relation_edges(candidate_edges[:candidate_limit])

    node_ids = set(selected_ids)
    edges: list[sqlite3.Row] = []
    for edge in ordered_edges:
        endpoints = {str(edge["src"]), str(edge["dst"])}
        additions = endpoints - node_ids
        if len(node_ids) + len(additions) > limit:
            truncated = True
            continue
        node_ids.update(additions)
        if len(edges) < limit:
            edges.append(edge)
        else:
            truncated = True
            break

    nodes = _nodes_by_id(connection, node_ids)
    result: JsonObject = {
        "term": term,
        "terms": list(terms),
        "node_limit": limit,
        "edge_limit": limit,
        "selected_count": len(selected),
        "nodes": nodes,
        "edges": [row_dict(row) for row in edges],
        "truncated": truncated,
    }
    if with_rationale:
        paths = sorted({str(node["path"]) for node in nodes if node["path"]})
        result["rationale_query"] = {
            "query": f"ContextUnity {term} rationale incident decision",
            "verify_authority": True,
            "authority_paths": paths,
            "note": "Query MemPalace separately; verify hits against current code and planner authority.",
        }
    return result


def _path_edge_rank(edge: sqlite3.Row, profile: str) -> tuple[int, tuple[int, str, int, int]]:
    """Rank equal-depth path candidates using exact edge semantics only."""
    preferred = _IMPACT_CATEGORY_EDGES.get(profile, frozenset())
    return (0 if str(edge["kind"]) in preferred else 1, _impact_edge_sort_key(edge))


def find_path(
    connection: sqlite3.Connection,
    start: str,
    end: str,
    max_depth: int = 8,
    limit: int = 80,
    profile: str = "runtime",
) -> JsonObject:
    connection.row_factory = sqlite3.Row
    if profile not in _IMPACT_PROFILES:
        raise LocalEvidenceInvalidArgumentError(f"unsupported path profile: {profile}")
    start_resolution, starts = _resolve_one(connection, start, candidate_limit=limit)
    end_resolution, ends = _resolve_one(connection, end, candidate_limit=limit)
    if not starts or not ends:
        return {
            "start": start,
            "end": end,
            "start_resolution": start_resolution,
            "end_resolution": end_resolution,
            "nodes": [],
            "edges": [],
            "found": False,
            "truncated": False,
        }
    queue = deque((node_id, 0) for node_id in starts)
    previous: dict[str, tuple[str, sqlite3.Row] | None] = {node_id: None for node_id in starts}
    target: str | None = None
    truncated = bool(start_resolution.get("projection_truncated")) or bool(
        end_resolution.get("projection_truncated")
    )
    while queue:
        current, depth = queue.popleft()
        if current in ends:
            target = current
            break
        if depth >= max_depth:
            continue
        remaining = max(0, limit - len(previous))
        if remaining == 0:
            truncated = True
            continue
        outgoing_probe = _edges_for_ids(
            connection,
            {current},
            "out",
            row_limit=remaining * 8 + 1,
        )
        if len(outgoing_probe) > remaining:
            truncated = True
        outgoing = sorted(outgoing_probe, key=lambda edge: _path_edge_rank(edge, profile))
        for edge in outgoing[:remaining]:
            destination = str(edge["dst"])
            if destination not in previous:
                previous[destination] = (current, edge)
                queue.append((destination, depth + 1))
    if target is None:
        return {
            "start": start,
            "end": end,
            "start_resolution": start_resolution,
            "end_resolution": end_resolution,
            "nodes": [],
            "edges": [],
            "found": False,
            "truncated": truncated,
        }
    path_edges: list[sqlite3.Row] = []
    cursor = target
    while (link := previous[cursor]) is not None:
        parent, edge = link
        path_edges.append(edge)
        cursor = parent
    path_edges.reverse()
    node_ids = {
        target,
        *(str(edge["src"]) for edge in path_edges),
        *(str(edge["dst"]) for edge in path_edges),
    }
    return {
        "start": start,
        "end": end,
        "found": True,
        "truncated": truncated,
        "start_resolution": start_resolution,
        "end_resolution": end_resolution,
        "nodes": _nodes_by_id(connection, node_ids),
        "edges": [row_dict(row) for row in path_edges],
        "ranking": {
            "profile": profile,
            "score": sum(_path_edge_rank(edge, profile)[0] for edge in path_edges),
            "edge_kinds": [str(edge["kind"]) for edge in path_edges],
            "confidence": "exact",
            "heuristics_used": False,
        },
    }


def neighbors(
    connection: sqlite3.Connection,
    selector: str,
    direction: str = "both",
    depth: int = 1,
    limit: int = MAX_GRAPH_NODES,
    *,
    profile: str | None = None,
) -> JsonObject:
    connection.row_factory = sqlite3.Row
    if profile is not None and profile not in _IMPACT_PROFILES:
        raise LocalEvidenceInvalidArgumentError(f"unsupported neighbors profile: {profile}")
    resolution, start = _resolve_one(connection, selector, candidate_limit=limit)
    if not start:
        return {
            "selector": selector,
            "resolution": resolution,
            "nodes": [],
            "edges": [],
            "truncated": False,
        }
    visited = set(start)
    frontier = set(start)
    result_edges: dict[int, sqlite3.Row] = {}
    suppressed_hubs: set[str] = set()
    truncated = bool(resolution.get("projection_truncated"))
    for level in range(depth):
        if level > 0:
            hubs = _high_degree_nodes(connection, frontier)
            suppressed_hubs.update(hubs)
            frontier -= hubs
        if not frontier:
            break
        candidate_limit = limit * 8 + 1
        rows = _edges_for_ids(
            connection,
            frontier,
            direction,
            row_limit=candidate_limit,
        )
        if len(rows) == candidate_limit:
            truncated = True
        ordered_rows = _dedupe_relation_edges(rows[: limit * 8])
        ordered_rows.sort(key=lambda edge: _profile_edge_sort_key(edge, profile))
        next_frontier: set[str] = set()
        for edge in ordered_rows:
            endpoints = {str(edge["src"]), str(edge["dst"])}
            additions = endpoints - visited
            if len(visited) + len(additions) > limit:
                truncated = True
                continue
            if len(result_edges) >= limit:
                truncated = True
                break
            visited.update(additions)
            next_frontier.update(additions)
            result_edges[int(edge["id"])] = edge
        frontier = next_frontier
        if not frontier:
            break
    return {
        "selector": selector,
        "resolution": resolution,
        "nodes": _nodes_by_id(connection, visited),
        "edges": [row_dict(row) for row in _dedupe_relation_edges(result_edges.values())],
        "suppressed_hubs": _nodes_by_id(connection, suppressed_hubs),
        "truncated": truncated,
    }


def impact(
    connection: sqlite3.Connection,
    selector: str,
    depth: int = 3,
    limit: int = MAX_GRAPH_NODES,
    view: str = "full",
    profile: str = "runtime",
) -> JsonObject:
    connection.row_factory = sqlite3.Row
    if limit < 1:
        raise LocalEvidenceInvalidArgumentError("impact limit must be positive")
    if view not in {"full", "summary", "paths-only"}:
        raise LocalEvidenceInvalidArgumentError(f"unsupported impact view: {view}")
    if profile not in _IMPACT_PROFILES:
        raise LocalEvidenceInvalidArgumentError(f"unsupported impact profile: {profile}")

    resolution, start = _resolve_one(connection, selector, candidate_limit=limit)
    if not start:
        empty: JsonObject = {
            "selector": selector,
            "resolution": resolution,
            "mode": view,
            "requested_depth": depth,
            "reached_depth": 0,
            "limit": limit,
            "node_count": 0,
            "edge_count": 0,
            "truncated": False,
            "analysis": _impact_analysis(
                profile=profile,
                levels=[],
                edges=[],
                reached_depth=0,
                truncated=False,
                item_limit=limit,
            ),
        }
        if view == "paths-only":
            empty["paths"] = []
        elif view == "summary":
            empty["levels"] = []
            empty["edge_kinds"] = {}
        else:
            empty["levels"] = []
            empty["edges"] = []
        return empty
    visited = set(start)
    frontier = set(start)
    levels: list[_ImpactLevel] = [{"depth": 0, "nodes": _nodes_by_id(connection, start)}]
    edges: dict[int, sqlite3.Row] = {}
    truncated = bool(resolution.get("projection_truncated"))
    for current_depth in range(1, depth + 1):
        candidate_limit = limit * 8 + 1
        incoming_probe = _edges_for_ids(
            connection,
            frontier,
            "in",
            row_limit=candidate_limit,
        )
        if len(incoming_probe) == candidate_limit:
            truncated = True
        incoming = _dedupe_relation_edges(
            sorted(incoming_probe[: limit * 8], key=_impact_edge_sort_key)
        )
        next_frontier: set[str] = set()
        for edge in incoming:
            source = str(edge["src"])
            if source not in visited and source not in next_frontier:
                if len(visited) + len(next_frontier) >= limit:
                    truncated = True
                    continue
                next_frontier.add(source)
            if source in visited or source in next_frontier:
                if len(edges) >= limit:
                    truncated = True
                    continue
                edges[int(edge["id"])] = edge
        visited |= next_frontier
        levels.append({"depth": current_depth, "nodes": _nodes_by_id(connection, next_frontier)})
        frontier = next_frontier
        if not frontier:
            break

    edge_rows = [row_dict(row) for row in _dedupe_relation_edges(edges.values())]
    boundary_edges, boundary_truncated = _outgoing_impact_boundary_edges(
        connection,
        set(start),
        limit=limit,
    )
    analysis_edge_rows = [
        row_dict(row) for row in _dedupe_relation_edges([*edges.values(), *boundary_edges])
    ]
    common: JsonObject = {
        "selector": selector,
        "resolution": resolution,
        "mode": view,
        "requested_depth": depth,
        "reached_depth": int(levels[-1]["depth"]),
        "limit": limit,
        "node_count": len(visited),
        "edge_count": len(edge_rows),
        "truncated": truncated or boundary_truncated,
        "analysis": _impact_analysis(
            profile=profile,
            levels=levels,
            edges=analysis_edge_rows,
            reached_depth=int(levels[-1]["depth"]),
            truncated=truncated or boundary_truncated,
            item_limit=limit,
        ),
    }
    if view == "paths-only":
        common["paths"] = _source_paths(node for level in levels for node in level["nodes"])
        return common
    if view == "summary":
        common["levels"] = [
            {
                "depth": level["depth"],
                "node_count": len(level["nodes"]),
                "kinds": dict(
                    sorted(Counter(str(node["kind"]) for node in level["nodes"]).items())
                ),
                "paths": _source_paths(level["nodes"]),
            }
            for level in levels
        ]
        common["edge_kinds"] = dict(
            sorted(Counter(str(edge["kind"]) for edge in edge_rows).items())
        )
        return common
    common["levels"] = [{"depth": level["depth"], "nodes": level["nodes"]} for level in levels]
    common["edges"] = edge_rows
    return common


def _exact_ownership(
    connection: sqlite3.Connection,
    node_ids: set[str],
    *,
    limit: int,
) -> list[JsonObject]:
    """Resolve manifest/path-derived component nodes already materialized by the indexer."""
    incoming = _edges_for_ids(connection, node_ids, "in", row_limit=limit * 8 + 1)
    owner_ids = {str(edge["src"]) for edge in incoming if edge["kind"] in {"owns", "contains"}}
    owners = _nodes_by_id(connection, owner_ids)
    return [node for node in owners if node["kind"] in {"component", "module"}][:limit]


def explain(
    connection: sqlite3.Connection,
    selector: str,
    *,
    depth: int = 2,
    limit: int = 80,
    profile: str = "runtime",
) -> JsonObject:
    """Compose existing bounded graph primitives into one exact symbol explanation."""
    connection.row_factory = sqlite3.Row
    resolution, selected = _resolve_one(connection, selector, candidate_limit=limit)
    if not selected:
        return {
            "selector": selector,
            "resolution": resolution,
            "ownership": [],
            "boundaries": [],
            "neighbors": {},
            "impact": {},
            "slice": {},
            "composed_from": ["impact", "neighbors", "slice"],
            "confidence": "exact",
            "heuristics_used": False,
            "truncated": bool(resolution.get("projection_truncated")),
        }
    boundary_rows, boundary_truncated = _outgoing_impact_boundary_edges(
        connection,
        selected,
        limit=limit,
    )
    neighbor_result = neighbors(connection, selector, "both", 1, limit, profile=profile)
    impact_result = impact(connection, selector, depth, limit, "summary", profile)
    slice_result = slice_evidence(connection, selector, limit=limit, profile=profile)
    neighbor_nodes = _require_json_objects(neighbor_result.get("nodes"), field="neighbors.nodes")
    neighbor_edges = _require_json_objects(neighbor_result.get("edges"), field="neighbors.edges")
    suppressed_hubs = _require_json_objects(
        neighbor_result.get("suppressed_hubs"), field="neighbors.suppressed_hubs"
    )
    slice_groups = _require_json_object(slice_result.get("groups"), field="slice.groups")
    return {
        "selector": selector,
        "resolution": resolution,
        "ownership": _exact_ownership(connection, selected, limit=limit),
        "boundaries": [row_dict(row) for row in boundary_rows],
        "neighbors": {
            "node_count": len(neighbor_nodes),
            "edge_count": len(neighbor_edges),
            "edge_kinds": dict(
                sorted(Counter(str(edge["kind"]) for edge in neighbor_edges).items())
            ),
            "paths": _source_paths(neighbor_nodes),
            "suppressed_hub_count": len(suppressed_hubs),
        },
        "impact": impact_result,
        "slice": {
            "group_counts": {
                key: len(_require_json_objects(value, field=f"slice.groups.{key}"))
                for key, value in sorted(slice_groups.items())
            },
            "missing": slice_result["missing"],
        },
        "composed_from": ["impact", "neighbors", "slice"],
        "confidence": "exact",
        "heuristics_used": False,
        "truncated": bool(
            boundary_truncated
            or neighbor_result["truncated"]
            or impact_result["truncated"]
            or not slice_result["complete"]
        ),
    }


def diff_impact(
    connection: sqlite3.Connection,
    changed_paths: list[str],
    *,
    depth: int = 2,
    limit: int = 80,
    profile: str = "release",
) -> JsonObject:
    """Aggregate existing file-selector impact projections for a bounded Git changed set."""
    changed_path_count = len(changed_paths)
    if changed_path_count > limit:
        changed_paths = changed_paths[:limit]
        truncated = True
    else:
        truncated = False
    changes: list[JsonObject] = []
    categories: set[str] = set()
    gates: set[str] = set()
    reasons: set[str] = set()
    evidence: list[JsonObject] = []
    risk_rank = {"low": 0, "medium": 1, "high": 2}
    risk_level = "low"
    resolved_count = 0
    for path in changed_paths:
        result = impact(
            connection,
            f"file:{path}",
            depth,
            limit,
            "summary",
            profile,
        )
        analysis = _require_json_object(result.get("analysis"), field="impact.analysis")
        resolution = _require_json_object(result.get("resolution"), field="impact.resolution")
        candidate_ids = {
            str(candidate["id"])
            for candidate in _require_json_objects(
                resolution.get("candidates", []), field="impact.resolution.candidates"
            )
        }
        owners = _exact_ownership(connection, candidate_ids, limit=limit)
        if resolution.get("status") == "resolved":
            resolved_count += 1
        categories.update(
            _require_strings(analysis.get("affected_categories"), field="impact.categories")
        )
        gates.update(_require_strings(analysis.get("recommended_gates"), field="impact.gates"))
        reasons.update(_require_strings(analysis.get("reasons"), field="impact.reasons"))
        evidence.extend(_require_json_objects(analysis.get("evidence"), field="impact.evidence"))
        candidate_risk = analysis.get("risk_level")
        if not isinstance(candidate_risk, str):
            raise LocalEvidenceInvariantError("Code Map impact risk level must be a string")
        if risk_rank[candidate_risk] > risk_rank[risk_level]:
            risk_level = candidate_risk
        truncated = truncated or bool(result["truncated"])
        changes.append(
            {
                "path": path,
                "resolution": resolution,
                "node_count": result["node_count"],
                "edge_count": result["edge_count"],
                "ownership": owners,
                "analysis": {
                    "risk_level": analysis["risk_level"],
                    "reasons": analysis["reasons"],
                    "affected_categories": analysis["affected_categories"],
                    "recommended_gates": analysis["recommended_gates"],
                },
            }
        )
    return {
        "changed_path_count": changed_path_count,
        "analyzed_path_count": len(changed_paths),
        "resolved_path_count": resolved_count,
        "changes": changes,
        "analysis": {
            "profile": profile,
            "risk_level": risk_level,
            "reasons": sorted(reasons)[:limit],
            "affected_categories": sorted(categories)[:limit],
            "recommended_gates": sorted(gates)[:limit],
            "evidence": evidence[:limit],
            "caveats": [
                "Diff impact composes file-selector graph evidence; it does not infer dynamic runtime behavior."
            ][:limit],
        },
        "heuristics_used": False,
        "truncated": truncated,
    }


def slice_evidence(
    connection: sqlite3.Connection,
    selector: str,
    limit: int = 80,
    *,
    profile: str | None = None,
) -> JsonObject:
    """Return a bounded evidence slice for an RPC, file, module, or symbol."""
    if selector.startswith("rpc:"):
        return slice_rpc(connection, selector, limit=limit)
    graph = neighbors(connection, selector, direction="both", depth=2, limit=limit, profile=profile)
    nodes = graph.get("nodes", [])
    if not isinstance(nodes, list):
        nodes = []
    groups: dict[str, list[JsonObject]] = {
        "callers": [],
        "handlers": [],
        "tests": [],
        "config": [],
        "permissions": [],
        "contracts": [],
        "dependencies": [],
    }
    selected_path = selector.removeprefix("file:")
    for raw in nodes:
        if not isinstance(raw, dict):
            continue
        node = raw
        kind = str(node.get("kind", ""))
        if kind == "test":
            groups["tests"].append(node)
        elif kind == "entrypoint":
            groups["callers"].append(node)
        elif kind == "config":
            groups["config"].append(node)
        elif kind == "permission":
            groups["permissions"].append(node)
        elif kind in {"rpc", "message", "service"}:
            groups["contracts"].append(node)
        elif kind == "function" and str(node.get("path", "")) != selected_path:
            groups["dependencies"].append(node)
    required = ("tests",) if selector.startswith(("file:", "module:")) else ("callers", "tests")
    missing = [name[:-1] if name.endswith("s") else name for name in required if not groups[name]]
    return {
        "selector": selector,
        "resolution": graph.get("resolution", {}),
        "complete": not missing,
        "missing": missing,
        "groups": groups,
        "edges": graph.get("edges", []),
        "suppressed_hubs": graph.get("suppressed_hubs", []),
        "truncated": bool(graph.get("truncated", False)),
    }


def slice_rpc(
    connection: sqlite3.Connection,
    selector: str,
    limit: int = 80,
) -> JsonObject:
    """Return one coherently bounded RPC evidence slice."""
    connection.row_factory = sqlite3.Row
    resolution, rpc_ids = _resolve_one(connection, selector, candidate_limit=limit)
    rpc_ids = {
        node_id
        for node_id in rpc_ids
        if connection.execute("SELECT kind FROM nodes WHERE id = ?", (node_id,)).fetchone()[0]
        == "rpc"
    }
    probe_limit = limit * 8 + 1
    incoming = _edges_for_ids(connection, rpc_ids, "in", row_limit=probe_limit)
    outgoing = _edges_for_ids(connection, rpc_ids, "out", row_limit=probe_limit)
    truncated = len(incoming) == probe_limit or len(outgoing) == probe_limit
    incoming = incoming[: limit * 8]
    outgoing = outgoing[: limit * 8]
    direct_callers = {str(edge["src"]) for edge in incoming if edge["kind"] == "calls_rpc"}
    upstream_probe = _edges_for_ids(connection, direct_callers, "in", row_limit=probe_limit)
    if len(upstream_probe) == probe_limit:
        truncated = True
    upstream_edges = [edge for edge in upstream_probe[: limit * 8] if edge["kind"] == "calls"]
    callers = direct_callers | {str(edge["src"]) for edge in upstream_edges}
    direct_tests = {str(edge["src"]) for edge in incoming if edge["kind"] == "tests"}
    handlers = {str(edge["dst"]) for edge in outgoing if edge["kind"] == "handles"}
    runtime = callers | handlers
    dependencies: set[str] = set()
    frontier = set(runtime)
    call_edges: list[sqlite3.Row] = []
    for _ in range(3):
        call_probe = _edges_for_ids(connection, frontier, "out", row_limit=probe_limit)
        if len(call_probe) == probe_limit:
            truncated = True
        outgoing_calls = [edge for edge in call_probe[: limit * 8] if edge["kind"] == "calls"]
        call_edges.extend(outgoing_calls)
        frontier = {str(edge["dst"]) for edge in outgoing_calls} - runtime - dependencies
        dependencies |= frontier
        if not frontier:
            break
    evidence_nodes = runtime | dependencies
    runtime_edges = _edges_for_ids(connection, evidence_nodes, "out", row_limit=probe_limit)
    test_probe = _edges_for_ids(connection, runtime, "in", row_limit=probe_limit)
    if len(runtime_edges) == probe_limit or len(test_probe) == probe_limit:
        truncated = True
    runtime_edges = runtime_edges[: limit * 8]
    test_edges = [edge for edge in test_probe[: limit * 8] if edge["kind"] == "tests"]
    indirect_test_targets = {
        str(edge["src"]): str(edge["dst"]) for edge in test_edges if str(edge["dst"]) in runtime
    }
    tests = direct_tests | set(indirect_test_targets)
    sdk_callers = {
        node_id
        for node_id in callers
        if str(
            connection.execute("SELECT path FROM nodes WHERE id = ?", (node_id,)).fetchone()[0]
        ).startswith("packages/")
    }
    test_coverage = {
        "direct_rpc": len(direct_tests),
        "sdk_contract": sum(target in sdk_callers for target in indirect_test_targets.values()),
        "product_call_path": sum(
            target in callers - sdk_callers for target in indirect_test_targets.values()
        ),
        "handler": sum(target in handlers for target in indirect_test_targets.values()),
    }
    config = {
        str(edge["dst"])
        for edge in runtime_edges
        if edge["kind"] == "reads_config" and str(edge["src"]) in evidence_nodes
    }
    permissions = {
        str(edge["dst"])
        for edge in runtime_edges
        if edge["kind"] == "uses_permission" and str(edge["src"]) in evidence_nodes
    }
    contracts = {
        str(edge["dst"])
        for edge in outgoing
        if edge["kind"] in {"request_type", "response_type", "belongs_to_service"}
    }
    raw_groups = {
        "rpcs": rpc_ids,
        "callers": callers,
        "handlers": handlers,
        "tests": tests,
        "config": config,
        "permissions": permissions,
        "contracts": contracts,
        "dependencies": dependencies,
    }
    selected_ids: set[str] = set()
    groups: JsonObject = {}
    for name, values in raw_groups.items():
        available = sorted(values - selected_ids)
        capacity = max(0, limit - len(selected_ids))
        selected_for_group = set(available[:capacity])
        if len(selected_for_group) < len(available):
            truncated = True
        selected_ids.update(selected_for_group)
        groups[name] = _nodes_by_id(connection, selected_for_group)

    relevant = [
        *incoming,
        *outgoing,
        *upstream_edges,
        *runtime_edges,
        *test_edges,
        *call_edges,
    ]
    coherent_edges = [
        edge
        for edge in sorted(
            {int(edge["id"]): edge for edge in relevant}.values(),
            key=_impact_edge_sort_key,
        )
        if str(edge["src"]) in selected_ids and str(edge["dst"]) in selected_ids
    ]
    if len(coherent_edges) > limit:
        truncated = True
    return {
        "selector": selector,
        "resolution": resolution,
        "complete": bool(rpc_ids and callers and handlers and tests),
        "missing": [
            name
            for name, values in (("caller", callers), ("handler", handlers), ("test", tests))
            if not values
        ],
        "groups": groups,
        "test_coverage": test_coverage,
        "edges": [row_dict(row) for row in coherent_edges[:limit]],
        "truncated": truncated,
    }


def unwired(connection: sqlite3.Connection, limit: int = 80) -> JsonObject:
    connection.row_factory = sqlite3.Row
    rpc_probe = connection.execute(
        "SELECT * FROM nodes WHERE kind = 'rpc' ORDER BY name, path, line LIMIT ?",
        (limit + 1,),
    ).fetchall()
    rpcs = rpc_probe[:limit]
    items: list[JsonObject] = []
    for rpc in rpcs:
        rpc_id = str(rpc["id"])
        incoming_edges = _edges_for_ids(connection, {rpc_id}, "in")
        outgoing_edges = _edges_for_ids(connection, {rpc_id}, "out")
        incoming = Counter(row["kind"] for row in incoming_edges)
        outgoing = Counter(row["kind"] for row in outgoing_edges)
        runtime = {str(edge["src"]) for edge in incoming_edges if edge["kind"] == "calls_rpc"} | {
            str(edge["dst"]) for edge in outgoing_edges if edge["kind"] == "handles"
        }
        indirect_tests = sum(
            1 for edge in _edges_for_ids(connection, runtime, "in") if edge["kind"] == "tests"
        )
        present = {
            "calls_rpc": incoming["calls_rpc"],
            "handles": outgoing["handles"],
            "tests": incoming["tests"] + indirect_tests,
        }
        missing = [kind for kind, count in present.items() if not count]
        if missing:
            item = row_dict(rpc)
            item["missing"] = missing
            items.append(item)
    return {
        "rpcs": items,
        "truncated": len(rpc_probe) > limit,
        "note": "Missing evidence is not proof of missing runtime behavior.",
    }


_RPC_ALLOWLIST: dict[str, str] = {}


def _rpc_classifications(
    connection: sqlite3.Connection, *, limit: int
) -> tuple[list[JsonObject], bool]:
    """Classify bounded RPC wiring evidence without treating index absence as runtime proof."""
    probe = connection.execute(
        "SELECT * FROM nodes WHERE kind='rpc' ORDER BY name, path, line LIMIT ?",
        (limit + 1,),
    ).fetchall()
    name_counts = Counter(
        str(row[0])
        for row in connection.execute("SELECT name FROM nodes WHERE kind='rpc'").fetchall()
    )
    items: list[JsonObject] = []
    for rpc in probe[:limit]:
        rpc_id = str(rpc["id"])
        name = str(rpc["name"])
        incoming = _edges_for_ids(connection, {rpc_id}, "in")
        outgoing = _edges_for_ids(connection, {rpc_id}, "out")
        callers = {str(edge["src"]) for edge in incoming if edge["kind"] == "calls_rpc"}
        handlers = {str(edge["dst"]) for edge in outgoing if edge["kind"] == "handles"}
        runtime = callers | handlers
        direct_tests = {str(edge["src"]) for edge in incoming if edge["kind"] == "tests"}
        indirect_tests = {
            str(edge["src"])
            for edge in _edges_for_ids(connection, runtime, "in")
            if edge["kind"] == "tests"
        }
        tests = direct_tests | indirect_tests
        rationale = _RPC_ALLOWLIST.get(name)
        if name_counts[name] > 1:
            classification = "ambiguous"
        elif rationale is not None:
            classification = "intentionally_external"
        elif bool(rpc["generated"]) and not callers and not handlers and not tests:
            classification = "generated_declaration_only"
        elif not handlers:
            classification = "missing_handler"
        elif not callers:
            classification = "missing_production_caller"
        elif not tests:
            classification = "missing_test"
        else:
            classification = "complete"
        missing = [
            label
            for label, evidence in (
                ("handler", handlers),
                ("production_caller", callers),
                ("direct_or_indirect_test", tests),
            )
            if not evidence
        ]
        item: JsonObject = {
            "id": rpc_id,
            "name": name,
            "qualname": str(rpc["qualname"]),
            "path": str(rpc["path"]),
            "line": int(rpc["line"]),
            "classification": classification,
            "missing": missing,
            "caller_count": len(callers),
            "handler_count": len(handlers),
            "test_count": len(tests),
        }
        if rationale is not None:
            item["rationale"] = rationale
        items.append(item)
    return items, len(probe) > limit


def doctor(connection: sqlite3.Connection, limit: int = 80) -> JsonObject:
    connection.row_factory = sqlite3.Row
    error_probe = connection.execute(
        "SELECT * FROM errors ORDER BY path, line LIMIT ?", (limit + 1,)
    ).fetchall()
    errors = [row_dict(row) for row in error_probe[:limit]]
    ambiguous_probe = connection.execute(
        "SELECT name, count(*) FROM nodes WHERE kind = 'rpc' "
        "GROUP BY name HAVING count(*) > 1 ORDER BY name LIMIT ?",
        (limit + 1,),
    ).fetchall()
    ambiguous = [{"name": str(row[0]), "count": int(row[1])} for row in ambiguous_probe[:limit]]
    ambiguous_module_probe = connection.execute(
        "SELECT qualname, count(*) FROM nodes WHERE kind = 'module' AND generated = 0 "
        "GROUP BY qualname HAVING count(*) > 1 ORDER BY qualname LIMIT ?",
        (limit + 1,),
    ).fetchall()
    ambiguous_modules = [
        {"qualname": str(row[0]), "count": int(row[1])} for row in ambiguous_module_probe[:limit]
    ]
    quality_raw = metadata(connection, "quality")
    if quality_raw is None:
        raise LocalEvidenceInvariantError("Code Map quality snapshot is missing")
    try:
        quality = parse_json_object(quality_raw)
    except (json.JSONDecodeError, TypeError) as error:
        raise LocalEvidenceInvariantError("Code Map quality snapshot is invalid") from error
    rpc_classifications, rpc_classifications_truncated = _rpc_classifications(
        connection, limit=limit
    )
    rpc_classification_counts = Counter(str(item["classification"]) for item in rpc_classifications)
    confidence = quality.get("edges", {})
    heuristic = 0
    if isinstance(confidence, dict):
        distribution = confidence.get("confidence", {})
        if isinstance(distribution, dict):
            heuristic = sum(
                int(count)
                for name, count in distribution.items()
                if name != "exact" and isinstance(count, int)
            )
    return {
        "parse_errors": errors,
        "ambiguous_rpcs": ambiguous,
        "ambiguous_modules": ambiguous_modules,
        "heuristic_edges": heuristic,
        "rpc_classifications": rpc_classifications,
        "rpc_classification_counts": dict(sorted(rpc_classification_counts.items())),
        "quality": quality,
        "truncated": rpc_classifications_truncated
        or any(
            len(probe) > limit for probe in (error_probe, ambiguous_probe, ambiguous_module_probe)
        ),
    }


def status(connection: sqlite3.Connection) -> JsonObject:
    return {
        "corpus_hash": metadata(connection, "corpus_hash"),
        "index_version": metadata(connection, "index_version"),
        "schema_version": metadata(connection, "schema_version"),
        "root": metadata(connection, "root"),
        **counts(connection),
    }


def export_graph(connection: sqlite3.Connection, output: Path) -> JsonObject:
    connection.row_factory = sqlite3.Row
    nodes = [row_dict(row) for row in connection.execute("SELECT * FROM nodes ORDER BY id")]
    edges = [row_dict(row) for row in connection.execute("SELECT * FROM edges ORDER BY id")]
    payload = {
        "schema_version": metadata(connection, "schema_version"),
        "index_version": metadata(connection, "index_version"),
        "root": metadata(connection, "root"),
        "nodes": nodes,
        "edges": edges,
    }
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(output)
    return {"output": str(output), "nodes": len(nodes), "edges": len(edges)}


def dump(value: JsonObject) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))
