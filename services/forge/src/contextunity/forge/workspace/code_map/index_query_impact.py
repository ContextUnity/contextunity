from __future__ import annotations

import sqlite3
from collections import Counter

from ..exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceInvariantError
from . import index_query_relations as _relations
from . import index_query_selectors as _selectors
from . import index_query_traversal as _traversal
from .index_model import row_dict
from .index_query_relations import (
    IMPACT_PROFILES as _IMPACT_PROFILES,
)
from .index_query_relations import (
    MAX_GRAPH_NODES,
)
from .index_query_relations import (
    ImpactLevel as _ImpactLevel,
)
from .index_query_relations import (
    dedupe_relation_edges as _dedupe_relation_edges,
)
from .index_query_relations import (
    edges_for_ids as _edges_for_ids,
)
from .index_query_relations import (
    impact_analysis as _impact_analysis,
)
from .index_query_relations import (
    impact_edge_sort_key as _impact_edge_sort_key,
)
from .index_query_relations import (
    nodes_by_id as _nodes_by_id,
)
from .index_query_relations import (
    require_json_object as _require_json_object,
)
from .index_query_relations import (
    require_json_objects as _require_json_objects,
)
from .index_query_relations import (
    require_strings as _require_strings,
)
from .index_query_relations import (
    source_paths as _source_paths,
)
from .index_query_slices import slice_evidence
from .index_types import JsonObject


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

    resolution, start = _selectors.resolve_one(connection, selector, candidate_limit=limit)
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
    boundary_edges, boundary_truncated = _relations.outgoing_impact_boundary_edges(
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
    module_ids = {str(edge["src"]) for edge in incoming if edge["kind"] == "defines"}
    component_edges = _edges_for_ids(connection, module_ids, "in", row_limit=limit * 8 + 1)
    owner_ids = module_ids | {
        str(edge["src"]) for edge in component_edges if edge["kind"] == "contains"
    }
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
    resolution, selected = _selectors.resolve_one(connection, selector, candidate_limit=limit)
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
    boundary_rows, boundary_truncated = _relations.outgoing_impact_boundary_edges(
        connection,
        selected,
        limit=limit,
    )
    neighbor_result = _traversal.neighbors(connection, selector, "both", 1, limit, profile)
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
        if resolution.get("status") == "not_found":
            resolution = {**resolution, "status": "unresolved"}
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
                (
                    "Diff impact composes file-selector graph evidence; it does not infer "
                    "dynamic runtime behavior."
                )
            ][:limit],
        },
        "heuristics_used": False,
        "truncated": truncated,
    }
