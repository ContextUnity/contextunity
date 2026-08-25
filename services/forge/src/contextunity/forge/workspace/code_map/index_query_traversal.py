from __future__ import annotations

import sqlite3
from collections import deque

from ..exceptions import LocalEvidenceInvalidArgumentError
from . import index_query_selectors as _selectors
from .index_model import row_dict
from .index_query_relations import (
    IMPACT_CATEGORY_EDGES as _IMPACT_CATEGORY_EDGES,
)
from .index_query_relations import (
    IMPACT_PROFILES as _IMPACT_PROFILES,
)
from .index_query_relations import (
    MAX_GRAPH_NODES,
)
from .index_query_relations import (
    RUNTIME_EDGE_KINDS as _RUNTIME_EDGE_KINDS,
)
from .index_query_relations import (
    dedupe_relation_edges as _dedupe_relation_edges,
)
from .index_query_relations import (
    edges_for_ids as _edges_for_ids,
)
from .index_query_relations import (
    high_degree_nodes as _high_degree_nodes,
)
from .index_query_relations import (
    impact_edge_sort_key as _impact_edge_sort_key,
)
from .index_query_relations import (
    nodes_by_id as _nodes_by_id,
)
from .index_query_relations import (
    profile_edge_sort_key as _profile_edge_sort_key,
)
from .index_types import JsonObject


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
    start_resolution, starts = _selectors.resolve_one(connection, start, candidate_limit=limit)
    end_resolution, ends = _selectors.resolve_one(connection, end, candidate_limit=limit)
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
    profile: str = "release",
) -> JsonObject:
    connection.row_factory = sqlite3.Row
    if profile not in _IMPACT_PROFILES:
        raise LocalEvidenceInvalidArgumentError(f"unsupported neighbors profile: {profile}")
    resolution, start = _selectors.resolve_one(connection, selector, candidate_limit=limit)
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
        if profile == "runtime":
            rows = [row for row in rows if str(row["kind"]) in _RUNTIME_EDGE_KINDS]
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
    result: JsonObject = {
        "selector": selector,
        "resolution": resolution,
        "nodes": _nodes_by_id(connection, visited),
        "edges": [row_dict(row) for row in _dedupe_relation_edges(result_edges.values())],
        "suppressed_hubs": _nodes_by_id(connection, suppressed_hubs),
        "truncated": truncated,
    }
    result["hub_degree"] = len(result_edges)
    return result
