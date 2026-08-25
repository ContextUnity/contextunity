from __future__ import annotations

import sqlite3

from ..exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceInvariantError
from . import index_query_selectors as _selectors
from .index_model import row_dict
from .index_query_relations import (
    MAX_GRAPH_NODES,
)
from .index_query_relations import (
    dedupe_relation_edges as _dedupe_relation_edges,
)
from .index_query_relations import (
    edges_for_ids as _edges_for_ids,
)
from .index_query_relations import (
    nodes_by_id as _nodes_by_id,
)
from .index_query_relations import (
    query_marks as _marks,
)
from .index_query_relations import (
    require_json_object as _require_json_object,
)
from .index_query_selectors import (
    literal_like_pattern as _literal_like_pattern,
)
from .index_query_selectors import (
    literal_query_terms as _literal_query_terms,
)
from .index_types import JsonObject


def inspect_symbol(connection: sqlite3.Connection, selector: str, limit: int = 80) -> JsonObject:
    """Return one exact symbol with bounded direct relationships and test evidence."""
    connection.row_factory = sqlite3.Row
    resolution, node_ids = _selectors.resolve_one(connection, selector, candidate_limit=2)
    if resolution.get("status") != "resolved" or len(node_ids) != 1:
        return {"resolution": resolution}
    symbol_id = next(iter(node_ids))
    candidates = resolution.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != 1:
        raise LocalEvidenceInvariantError("Resolved inspect selector must have one candidate")
    symbol = _require_json_object(candidates[0], field="inspect symbol")
    inspect_kinds = {
        "calls",
        "calls_rpc",
        "handles",
        "imports",
        "reads_config",
        "references",
        "registers",
        "tests",
        "uses_permission",
    }
    incoming_probe = [
        row
        for row in _edges_for_ids(connection, {symbol_id}, "in", row_limit=(limit * 4) + 1)
        if str(row["kind"]) in inspect_kinds
    ]
    outgoing_probe = [
        row
        for row in _edges_for_ids(connection, {symbol_id}, "out", row_limit=(limit * 4) + 1)
        if str(row["kind"]) in inspect_kinds
    ]
    incoming = incoming_probe[:limit]
    outgoing = outgoing_probe[:limit]
    truncated = len(incoming_probe) > limit or len(outgoing_probe) > limit
    endpoint_ids = {
        str(value)
        for edge in (*incoming, *outgoing)
        for value in (edge["src"], edge["dst"])
        if str(value) != symbol_id
    }
    related_probe = _nodes_by_id(connection, endpoint_ids)
    related = related_probe[:limit]
    tests = [
        _inspect_node_summary(node)
        for node in related
        if node.get("kind") == "test"
        and any(str(edge["src"]) == node.get("id") for edge in incoming)
    ]
    indirect_tests, indirect_test_count, indirect_truncated = indirect_test_paths(
        connection,
        symbol_id,
        max_depth=8,
        limit=min(limit, 8),
    )
    return {
        "resolution": resolution,
        "symbol": symbol,
        "incoming": [row_dict(row) for row in incoming],
        "outgoing": [row_dict(row) for row in outgoing],
        "related_nodes": related,
        "tests": tests,
        "indirect_tests": indirect_tests,
        "indirect_test_count": indirect_test_count,
        "indirect_tests_truncated": indirect_truncated,
        "truncated": truncated or len(related_probe) > limit or indirect_truncated,
    }


def _inspect_node_summary(node: JsonObject) -> JsonObject:
    kind = str(node.get("kind") or "")
    selector_kind = "function" if kind == "test" else kind
    qualname = str(node.get("qualname") or "")
    raw_line = node.get("line")
    line = raw_line if type(raw_line) is int else 1
    raw_end_line = node.get("end_line")
    end_line = raw_end_line if type(raw_end_line) is int else line
    return {
        "selector": f"{selector_kind}:{qualname}",
        "kind": kind,
        "name": str(node.get("name") or ""),
        "qualname": qualname,
        "path": str(node.get("path") or ""),
        "line": line,
        "end_line": end_line,
    }


def _inspect_edge_summary(edge: sqlite3.Row) -> JsonObject:
    return {
        "kind": str(edge["kind"]),
        "path": str(edge["path"]),
        "line": int(edge["line"]),
        "evidence": str(edge["evidence"]),
        "confidence": str(edge["confidence"]),
    }


def indirect_test_paths(
    connection: sqlite3.Connection,
    symbol_id: str,
    *,
    max_depth: int,
    limit: int,
) -> tuple[list[JsonObject], int, bool]:
    """Return shortest exact test-to-symbol call paths without structural edges."""
    paths: dict[str, list[sqlite3.Row]] = {symbol_id: []}
    frontier = {symbol_id}
    evidence: dict[str, list[sqlite3.Row]] = {}
    visited = {symbol_id}
    visit_limit = max(200, limit * 50)
    truncated = False
    for _depth in range(max_depth):
        if not frontier or len(visited) >= visit_limit:
            truncated = truncated or bool(frontier)
            break
        marks, values = _marks(sorted(frontier))
        rows = connection.execute(
            "SELECT id, src, dst, kind, path, line, evidence, confidence "
            "FROM edge_relations WHERE dst IN ("
            + marks
            + ") AND kind IN ('calls', 'calls_rpc', 'tests') "
            "AND confidence IN ('exact', 'high') ORDER BY path, line, id",
            values,
        ).fetchall()
        test_sources = {
            str(node["id"])
            for node in _nodes_by_id(connection, {str(edge["src"]) for edge in rows})
            if node.get("kind") == "test"
        }
        next_frontier: set[str] = set()
        for edge in rows:
            source = str(edge["src"])
            destination = str(edge["dst"])
            candidate = [edge, *paths[destination]]
            if str(edge["kind"]) == "tests":
                if len(candidate) > 1 and source not in evidence:
                    evidence[source] = candidate
                elif source not in visited:
                    visited.add(source)
                    paths[source] = candidate
                    next_frontier.add(source)
                continue
            if source in test_sources and source not in visited and len(candidate) > 1:
                evidence.setdefault(source, candidate)
                continue
            if source not in visited:
                visited.add(source)
                paths[source] = candidate
                next_frontier.add(source)
        frontier = next_frontier
    ordered = sorted(evidence.items(), key=lambda item: (len(item[1]), item[0]))
    truncated = truncated or len(ordered) > limit
    selected = ordered[:limit]
    selected_node_ids = {
        node_id
        for _test_id, edges in selected
        for node_id in [str(edges[0]["src"]), *(str(edge["dst"]) for edge in edges)]
    }
    selected_nodes = {str(node["id"]): node for node in _nodes_by_id(connection, selected_node_ids)}
    results: list[JsonObject] = []
    for test_id, edges in selected:
        test = selected_nodes.get(test_id)
        if test is None or test.get("kind") != "test":
            continue
        node_path = [str(edges[0]["src"]), *(str(edge["dst"]) for edge in edges)]
        results.append(
            {
                "test": _inspect_node_summary(test),
                "hops": len(edges),
                "path": [
                    _inspect_node_summary(selected_nodes[node_id])
                    for node_id in node_path
                    if node_id in selected_nodes
                ],
                "edges": [_inspect_edge_summary(edge) for edge in edges],
            }
        )
    return results, len(ordered), truncated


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

    terms = _literal_query_terms(term)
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
    endpoint_ids = {str(value) for edge in ordered_edges for value in (edge["src"], edge["dst"])}
    if endpoint_ids:
        marks, values = _marks(sorted(endpoint_ids))
        module_ids = {
            str(row[0])
            for row in connection.execute(
                f"SELECT id FROM nodes WHERE id IN ({marks}) AND kind = 'module'", values
            )
        }
        derived_owners = [
            edge
            for edge in _edges_for_ids(connection, module_ids, "in", row_limit=candidate_limit)
            if str(edge["kind"]) == "contains"
        ]
        ordered_edges = _dedupe_relation_edges([*ordered_edges, *derived_owners])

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
            "note": (
                "Query MemPalace separately; verify hits against current code and planner "
                "authority."
            ),
        }
    return result
