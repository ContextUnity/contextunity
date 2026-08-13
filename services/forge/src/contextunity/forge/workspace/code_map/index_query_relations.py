from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

from contextunity.core.types import is_object_dict, is_object_list

from ..exceptions import LocalEvidenceInvariantError
from .index_model import row_dict
from .index_types import JsonObject, normalize_json

MAX_GRAPH_NODES = 500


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


IMPACT_PROFILES = frozenset({"runtime", "contract", "security", "config", "tests", "release"})


RUNTIME_EDGE_KINDS = frozenset({"calls", "calls_rpc", "handles", "imports", "references"})


IMPACT_CATEGORY_EDGES = {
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
    IMPACT_CATEGORY_EDGES["contract"]
    | IMPACT_CATEGORY_EDGES["security"]
    | IMPACT_CATEGORY_EDGES["config"]
)


class ImpactLevel(TypedDict):
    depth: int
    nodes: list[JsonObject]


def require_json_object(value: object, *, field: str) -> JsonObject:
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


def require_json_objects(value: object, *, field: str) -> list[JsonObject]:
    """Narrow one internal graph list before composing a public response."""
    if not is_object_list(value):
        raise LocalEvidenceInvariantError(f"Code Map {field} must be a list")
    return [require_json_object(item, field=field) for item in value]


def require_strings(value: object, *, field: str) -> list[str]:
    """Narrow a bounded response field that is contractually a string list."""
    if not is_object_list(value) or any(not isinstance(item, str) for item in value):
        raise LocalEvidenceInvariantError(f"Code Map {field} must be a string list")
    return [item for item in value if isinstance(item, str)]


def query_marks(values: Iterable[object]) -> tuple[str, tuple[object, ...]]:
    items = tuple(values)
    return ",".join("?" for _ in items), items


def nodes_by_id(connection: sqlite3.Connection, ids: set[str]) -> list[JsonObject]:
    if not ids:
        return []
    marks, values = query_marks(sorted(ids))
    rows = connection.execute(
        f"SELECT * FROM nodes WHERE id IN ({marks}) ORDER BY path, line, kind",
        values,
    ).fetchall()
    return [row_dict(row) for row in rows]


def edges_for_ids(
    connection: sqlite3.Connection,
    ids: set[str],
    direction: str = "both",
    row_limit: int | None = None,
) -> list[sqlite3.Row]:
    if not ids:
        return []
    marks, values = query_marks(sorted(ids))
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
        "SELECT edge_relations.*, ROW_NUMBER() OVER ("
        "PARTITION BY src, dst, kind ORDER BY path, line, id"
        f") AS relation_rank FROM edge_relations WHERE {where}"
        ") WHERE relation_rank = 1 "
        "ORDER BY CASE kind "
        "WHEN 'calls' THEN 0 WHEN 'calls_rpc' THEN 1 WHEN 'handles' THEN 2 "
        "WHEN 'tests' THEN 3 WHEN 'registers' THEN 4 WHEN 'reads_config' THEN 5 "
        "WHEN 'uses_permission' THEN 6 WHEN 'imports' THEN 7 ELSE 100 END, "
        f"path, line, id{limit_clause}",
        params,
    ).fetchall()


def outgoing_impact_boundary_edges(
    connection: sqlite3.Connection,
    node_ids: set[str],
    *,
    limit: int,
) -> tuple[list[sqlite3.Row], bool]:
    """Return bounded boundary evidence owned by the selected graph nodes."""
    if not node_ids:
        return [], False
    node_marks, node_values = query_marks(sorted(node_ids))
    kind_marks, kind_values = query_marks(sorted(_IMPACT_BOUNDARY_EDGE_KINDS))
    rows = connection.execute(
        "SELECT id, src, dst, kind, path, line, evidence, confidence FROM ("
        "SELECT edge_relations.*, ROW_NUMBER() OVER ("
        "PARTITION BY src, dst, kind ORDER BY path, line, id"
        ") AS relation_rank FROM edge_relations "
        f"WHERE src IN ({node_marks}) AND kind IN ({kind_marks})"
        ") WHERE relation_rank = 1 "
        "ORDER BY CASE kind "
        "WHEN 'calls_rpc' THEN 1 WHEN 'handles' THEN 2 WHEN 'reads_config' THEN 5 "
        "WHEN 'uses_permission' THEN 6 ELSE 100 END, path, line, id LIMIT ?",
        (*node_values, *kind_values, limit + 1),
    ).fetchall()
    return rows[:limit], len(rows) > limit


def high_degree_nodes(connection: sqlite3.Connection, node_ids: set[str]) -> set[str]:
    if not node_ids:
        return set()
    marks, values = query_marks(sorted(node_ids))
    rows = connection.execute(
        f"SELECT node_id FROM ("
        f"SELECT src AS node_id FROM edge_relations WHERE src IN ({marks}) "
        f"UNION ALL SELECT dst AS node_id FROM edge_relations WHERE dst IN ({marks})"
        ") GROUP BY node_id HAVING count(*) >= ?",
        (*values, *values, HUB_DEGREE_THRESHOLD),
    ).fetchall()
    return {str(row[0]) for row in rows}


def dedupe_relation_edges(edges: Iterable[sqlite3.Row]) -> list[sqlite3.Row]:
    """Keep one deterministic source pointer per semantic relationship."""
    unique: dict[tuple[str, str, str], sqlite3.Row] = {}
    for edge in sorted(edges, key=impact_edge_sort_key):
        unique.setdefault((str(edge["src"]), str(edge["dst"]), str(edge["kind"])), edge)
    return list(unique.values())


def impact_edge_sort_key(edge: sqlite3.Row) -> tuple[int, str, int, int]:
    return (
        _IMPACT_EDGE_PRIORITY.get(str(edge["kind"]), 100),
        str(edge["path"]),
        int(edge["line"]),
        int(edge["id"]),
    )


def profile_edge_sort_key(edge: sqlite3.Row, profile: str | None) -> tuple[int, int, str, int, int]:
    """Prefer profile boundary evidence only inside composed operations."""
    preferred = IMPACT_CATEGORY_EDGES.get(profile or "", frozenset())
    return (0 if str(edge["kind"]) in preferred else 1, *impact_edge_sort_key(edge))


def source_paths(nodes: Iterable[JsonObject]) -> list[str]:
    return sorted(
        {str(node["path"]) for node in nodes if node["path"] and Path(str(node["path"])).suffix}
    )


def _impact_categories(nodes: list[JsonObject], edges: list[JsonObject]) -> set[str]:
    edge_kinds = {str(edge.get("kind", "")) for edge in edges}
    node_kinds = {str(node.get("kind", "")) for node in nodes}
    categories = {
        category for category, kinds in IMPACT_CATEGORY_EDGES.items() if edge_kinds & kinds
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
    preferred_edge_kinds = IMPACT_CATEGORY_EDGES.get(profile, frozenset())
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


def impact_analysis(
    *,
    profile: str,
    levels: list[ImpactLevel],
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
