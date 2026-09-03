from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path

from ..exceptions import LocalEvidenceInvariantError
from .index_inventory import counts
from .index_model import metadata, row_dict
from .index_query_relations import edges_for_ids as _edges_for_ids
from .index_types import JsonObject, parse_json_object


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
        "WITH rpc_probe AS ("
        "SELECT id, name, qualname, path, line, generated FROM nodes "
        "WHERE kind = 'rpc' ORDER BY name, path, line LIMIT ?"
        "), rpc_name_counts AS ("
        "SELECT name, count(*) AS name_count FROM nodes WHERE kind = 'rpc' GROUP BY name"
        "), caller_evidence AS ("
        "SELECT rpc.id AS rpc_id, count(DISTINCT edge.src) AS caller_count "
        "FROM rpc_probe rpc JOIN edge_relations edge "
        "ON edge.dst = rpc.id AND edge.kind = 'calls_rpc' GROUP BY rpc.id"
        "), handler_evidence AS ("
        "SELECT rpc.id AS rpc_id, count(DISTINCT edge.dst) AS handler_count "
        "FROM rpc_probe rpc JOIN edge_relations edge "
        "ON edge.src = rpc.id AND edge.kind = 'handles' GROUP BY rpc.id"
        "), runtime_nodes AS ("
        "SELECT rpc.id AS rpc_id, edge.src AS node_id FROM rpc_probe rpc "
        "JOIN edge_relations edge ON edge.dst = rpc.id AND edge.kind = 'calls_rpc' "
        "UNION SELECT rpc.id AS rpc_id, edge.dst AS node_id FROM rpc_probe rpc "
        "JOIN edge_relations edge ON edge.src = rpc.id AND edge.kind = 'handles'"
        "), test_evidence AS ("
        "SELECT rpc.id AS rpc_id, edge.src AS test_id FROM rpc_probe rpc "
        "JOIN edge_relations edge ON edge.dst = rpc.id AND edge.kind = 'tests' "
        "UNION SELECT runtime.rpc_id, edge.src AS test_id FROM runtime_nodes runtime "
        "JOIN edge_relations edge ON edge.dst = runtime.node_id AND edge.kind = 'tests'"
        "), test_counts AS ("
        "SELECT rpc_id, count(*) AS test_count FROM test_evidence GROUP BY rpc_id"
        ") SELECT rpc.id, rpc.name, rpc.qualname, rpc.path, rpc.line, rpc.generated, "
        "names.name_count, coalesce(callers.caller_count, 0) AS caller_count, "
        "coalesce(handlers.handler_count, 0) AS handler_count, "
        "coalesce(tests.test_count, 0) AS test_count FROM rpc_probe rpc "
        "JOIN rpc_name_counts names ON names.name = rpc.name "
        "LEFT JOIN caller_evidence callers ON callers.rpc_id = rpc.id "
        "LEFT JOIN handler_evidence handlers ON handlers.rpc_id = rpc.id "
        "LEFT JOIN test_counts tests ON tests.rpc_id = rpc.id "
        "ORDER BY rpc.name, rpc.path, rpc.line",
        (limit + 1,),
    ).fetchall()
    items: list[JsonObject] = []
    for rpc in probe[:limit]:
        rpc_id = str(rpc["id"])
        name = str(rpc["name"])
        caller_count = int(rpc["caller_count"])
        handler_count = int(rpc["handler_count"])
        test_count = int(rpc["test_count"])
        rationale = _RPC_ALLOWLIST.get(name)
        if int(rpc["name_count"]) > 1:
            classification = "ambiguous"
        elif rationale is not None:
            classification = "intentionally_external"
        elif bool(rpc["generated"]) and not caller_count and not handler_count and not test_count:
            classification = "generated_declaration_only"
        elif not handler_count:
            classification = "missing_handler"
        elif not caller_count:
            classification = "missing_production_caller"
        elif not test_count:
            classification = "missing_test"
        else:
            classification = "complete"
        missing = [
            label
            for label, evidence in (
                ("handler", handler_count),
                ("production_caller", caller_count),
                ("direct_or_indirect_test", test_count),
            )
            if not evidence
        ]
        missing_count = len(missing)
        item: JsonObject = {
            "id": rpc_id,
            "name": name,
            "qualname": str(rpc["qualname"]),
            "path": str(rpc["path"]),
            "line": int(rpc["line"]),
            "classification": classification,
            "missing": missing[:limit],
            "caller_count": caller_count,
            "handler_count": handler_count,
            "test_count": test_count,
        }
        if missing_count > limit:
            item["missing_count"] = missing_count
            item["missing_truncated"] = True
        if rationale is not None:
            item["rationale"] = rationale
        items.append(item)
    return items, len(probe) > limit


def _diagnostic_counts(connection: sqlite3.Connection) -> dict[str, int]:
    """Return total group sizes independently from the caller-bounded samples."""
    statements = {
        "parse_errors": "SELECT count(*) FROM errors",
        "ambiguous_rpcs": (
            "SELECT count(*) FROM (SELECT 1 FROM nodes WHERE kind = 'rpc' "
            "GROUP BY name HAVING count(*) > 1)"
        ),
        "ambiguous_modules": (
            "SELECT count(*) FROM (SELECT 1 FROM nodes WHERE kind = 'module' AND generated = 0 "
            "GROUP BY qualname HAVING count(*) > 1)"
        ),
        "rpc_classifications": "SELECT count(*) FROM nodes WHERE kind = 'rpc'",
    }
    counts: dict[str, int] = {}
    for name, statement in statements.items():
        row = connection.execute(statement).fetchone()
        if row is None or type(row[0]) is not int or row[0] < 0:
            raise LocalEvidenceInvariantError("Code Map diagnostic count is invalid")
        counts[name] = row[0]
    return counts


def doctor(connection: sqlite3.Connection, limit: int = 80, *, detail: bool = False) -> JsonObject:
    """Return count-only index health unless Doctor explicitly requests audit detail."""
    diagnostic_counts = _diagnostic_counts(connection)
    if not detail:
        return {
            "diagnostic_counts": diagnostic_counts,
            "index_counts": counts(connection),
        }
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
    shown_counts = {
        "parse_errors": len(errors),
        "ambiguous_rpcs": len(ambiguous),
        "ambiguous_modules": len(ambiguous_modules),
        "rpc_classifications": len(rpc_classifications),
    }
    omitted_diagnostics = {
        name: diagnostic_counts[name] - shown
        for name, shown in shown_counts.items()
        if diagnostic_counts[name] > shown
    }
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
        "diagnostic_counts": diagnostic_counts,
        "omitted_diagnostics": omitted_diagnostics,
        "quality": quality,
        "truncated": rpc_classifications_truncated or bool(omitted_diagnostics),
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
    edges = [
        row_dict(row) for row in connection.execute("SELECT * FROM edge_relations ORDER BY id")
    ]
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
