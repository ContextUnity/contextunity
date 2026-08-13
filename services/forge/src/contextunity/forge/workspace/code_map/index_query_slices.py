from __future__ import annotations

import sqlite3

from . import index_query_selectors as _selectors
from . import index_query_traversal as _traversal
from .index_model import row_dict
from .index_query_relations import (
    edges_for_ids as _edges_for_ids,
)
from .index_query_relations import (
    impact_edge_sort_key as _impact_edge_sort_key,
)
from .index_query_relations import (
    nodes_by_id as _nodes_by_id,
)
from .index_types import JsonObject


def slice_evidence(
    connection: sqlite3.Connection,
    selector: str,
    limit: int = 80,
    profile: str = "release",
) -> JsonObject:
    """Return a bounded evidence slice for an RPC, file, module, or symbol."""
    if selector.startswith("rpc:"):
        return slice_rpc(connection, selector, limit=limit)
    graph = _traversal.neighbors(
        connection,
        selector,
        direction="both",
        depth=2,
        limit=limit,
        profile=profile,
    )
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
    resolution, rpc_ids = _selectors.resolve_one(connection, selector, candidate_limit=limit)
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
