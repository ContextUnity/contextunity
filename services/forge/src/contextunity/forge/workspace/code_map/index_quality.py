"""Immutable Code Map quality snapshot computed inside an atomic rebuild."""

from __future__ import annotations

import sqlite3

from .index_types import JsonObject


def _rpc_quality(connection: sqlite3.Connection) -> JsonObject:
    """Compute RPC evidence coverage from one edge-kind-indexed read."""
    rpc_ids = {str(row[0]) for row in connection.execute("SELECT id FROM nodes WHERE kind = 'rpc'")}
    callers: set[str] = set()
    handlers: set[str] = set()
    tested: set[str] = set()
    runtime_rpcs: dict[str, set[str]] = {}
    rows = connection.execute(
        "SELECT src, dst, kind FROM edge_relations "
        "WHERE kind IN ('calls_rpc', 'handles', 'tests') "
        "ORDER BY kind, src, dst"
    ).fetchall()
    for row in rows:
        source, destination, kind = str(row[0]), str(row[1]), str(row[2])
        if kind == "calls_rpc" and destination in rpc_ids:
            callers.add(destination)
            runtime_rpcs.setdefault(source, set()).add(destination)
        elif kind == "handles" and source in rpc_ids:
            handlers.add(source)
            runtime_rpcs.setdefault(destination, set()).add(source)
        elif kind == "tests" and destination in rpc_ids:
            tested.add(destination)
    for row in rows:
        if str(row[2]) == "tests":
            tested.update(runtime_rpcs.get(str(row[1]), ()))
    return {
        "total": len(rpc_ids),
        "with_caller": len(callers),
        "with_handler": len(handlers),
        "with_test": len(tested),
        "complete": len(callers & handlers & tested),
    }


def quality_snapshot(
    connection: sqlite3.Connection,
    *,
    excluded_files: int,
    pruned_directories: int,
) -> JsonObject:
    """Compute one complete quality snapshot for an immutable database generation."""
    confidence = {
        str(row[0]): int(row[1])
        for row in connection.execute(
            "SELECT confidence, sum(occurrence_count) FROM edges "
            "GROUP BY confidence ORDER BY confidence"
        )
    }
    unique_relations = int(connection.execute("SELECT count(*) FROM edges").fetchone()[0])
    raw_occurrences = int(
        connection.execute("SELECT coalesce(sum(occurrence_count), 0) FROM edges").fetchone()[0]
    )
    node_total = int(connection.execute("SELECT count(*) FROM nodes").fetchone()[0])
    isolated_nodes = int(
        connection.execute(
            "SELECT count(*) FROM nodes n WHERE NOT EXISTS "
            "(SELECT 1 FROM edges e "
            "WHERE e.src_node_id = n.node_id OR e.dst_node_id = n.node_id)"
        ).fetchone()[0]
    )
    indexed_files = int(connection.execute("SELECT count(*) FROM files").fetchone()[0])
    return {
        "files": {
            "indexed": indexed_files,
            "excluded_files": excluded_files,
            "pruned_directories": pruned_directories,
        },
        "nodes": {"total": node_total, "isolated": isolated_nodes},
        "edges": {
            "total": raw_occurrences,
            "confidence": confidence,
            "raw_occurrences": raw_occurrences,
            "unique_relations": unique_relations,
            "repeated_relations": raw_occurrences - unique_relations,
        },
        "rpcs": _rpc_quality(connection),
    }


__all__ = ["quality_snapshot"]
