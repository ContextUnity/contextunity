"""Bounded architecture and hotspot analysis over the current Code Map."""

from __future__ import annotations

import sqlite3
from collections import Counter
from pathlib import PurePosixPath

from contextunity.core.types import JsonDict

from .code_map.index_types import JsonObject
from .exceptions import LocalEvidenceInvalidArgumentError

_PROFILE_EDGES = {
    "runtime": ("calls", "calls_rpc", "handles", "references"),
    "contract": ("calls_rpc", "handles", "imports", "registers"),
    "security": ("calls", "calls_rpc", "handles", "uses_permission"),
    "config": ("calls", "imports", "reads_config"),
    "tests": ("calls", "calls_rpc", "tests"),
    "release": (
        "calls",
        "calls_rpc",
        "handles",
        "imports",
        "reads_config",
        "references",
        "registers",
        "tests",
        "uses_permission",
    ),
}


def _component(path: str) -> str:
    parts = PurePosixPath(path).parts
    return "/".join(parts[:2]) if len(parts) >= 2 else path


def _directory_scope_sql(prefix: str, alias: str) -> tuple[str, list[object]]:
    escape = chr(92)
    escaped = (
        prefix.replace(escape, escape * 2).replace("%", f"{escape}%").replace("_", f"{escape}_")
    )
    return (
        f"({alias}.path = ? OR {alias}.path LIKE ? ESCAPE '{escape}')",
        [prefix, f"{escaped}/%"],
    )


def _matches_directory(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(f"{prefix}/")


def _validate_scope_path(value: str | None, *, field: str, maximum: int) -> None:
    """Require canonical repository-relative paths before using a SQL prefix."""
    if value is None:
        return
    path = PurePosixPath(value)
    if (
        not value
        or len(value) > maximum
        or "\x00" in value
        or "\\" in value
        or path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != value
    ):
        raise LocalEvidenceInvalidArgumentError(f"overview {field} is invalid")


def validate_overview_scope(
    *, component: str | None, path_prefix: str | None, source_class: str | None
) -> None:
    """Validate overview-only filters before any index-state result is returned."""
    _validate_scope_path(component, field="component", maximum=256)
    _validate_scope_path(path_prefix, field="path_prefix", maximum=512)
    if source_class not in {None, "any", "production", "test"}:
        raise LocalEvidenceInvalidArgumentError("overview source_class is invalid")


def _scope_sql(
    *, component: str | None, path_prefix: str | None, source_class: str | None, alias: str
) -> tuple[list[str], list[object]]:
    clauses: list[str] = []
    values: list[object] = []
    for prefix in (component, path_prefix):
        if prefix:
            clause, clause_values = _directory_scope_sql(prefix, alias)
            clauses.append(clause)
            values.extend(clause_values)
    if source_class == "production":
        clauses.append(f"{alias}.is_test = 0")
    elif source_class == "test":
        clauses.append(f"{alias}.is_test = 1")
    return clauses, values


def _node_summary(row: sqlite3.Row) -> JsonDict:
    kind = str(row["kind"])
    qualname = str(row["qualname"])
    selector_kind = "function" if kind == "test" else kind
    return {
        "selector": f"{selector_kind}:{qualname}",
        "kind": kind,
        "name": str(row["name"]),
        "qualname": qualname,
        "path": str(row["path"]),
        "line": int(row["line"]),
        "end_line": int(row["end_line"]),
    }


def _strong_components(graph: dict[str, set[str]], limit: int) -> tuple[list[list[str]], bool]:
    """Find bounded, deterministic SCCs without recursive DFS frames."""
    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    stacked: set[str] = set()
    cycles: list[list[str]] = []

    for root in sorted(graph):
        if root in indices:
            continue
        indices[root] = index
        lowlinks[root] = index
        index += 1
        stack.append(root)
        stacked.add(root)
        frames: list[tuple[str, list[str], int]] = [(root, sorted(graph.get(root, set())), 0)]
        while frames:
            node, targets, target_index = frames[-1]
            if target_index < len(targets):
                target = targets[target_index]
                frames[-1] = (node, targets, target_index + 1)
                if target not in indices:
                    indices[target] = index
                    lowlinks[target] = index
                    index += 1
                    stack.append(target)
                    stacked.add(target)
                    frames.append((target, sorted(graph.get(target, set())), 0))
                elif target in stacked:
                    lowlinks[node] = min(lowlinks[node], indices[target])
                continue

            frames.pop()
            if frames:
                parent = frames[-1][0]
                lowlinks[parent] = min(lowlinks[parent], lowlinks[node])
            if lowlinks[node] != indices[node]:
                continue
            component: list[str] = []
            while stack:
                member = stack.pop()
                stacked.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1 or node in graph.get(node, set()):
                cycles.append(sorted(component))

    ordered = sorted(cycles, key=lambda item: (-len(item), item))
    return ordered[:limit], len(ordered) > limit


def architecture_overview(
    connection: sqlite3.Connection,
    *,
    component: str | None,
    path_prefix: str | None,
    source_class: str | None,
    profile: str,
    limit: int,
) -> JsonObject:
    """Return deterministic topology, boundaries, hotspots, and import cycles."""
    validate_overview_scope(
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
    )
    connection.row_factory = sqlite3.Row
    scope, scope_values = _scope_sql(
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        alias="n",
    )
    where = f"WHERE {' AND '.join(scope)}" if scope else ""
    node_rows = connection.execute(
        f"SELECT kind, path, is_test FROM nodes n {where} ORDER BY path, kind",
        scope_values,
    ).fetchall()
    kind_counts = Counter(str(row["kind"]) for row in node_rows)
    component_counts = Counter(_component(str(row["path"])) for row in node_rows)

    edge_kinds = _PROFILE_EDGES[profile]
    marks = ",".join("?" for _ in edge_kinds)
    hotspot_clauses = [*scope, "n.kind IN ('function', 'test')"]
    hotspot_where = f"WHERE {' AND '.join(hotspot_clauses)}"
    hotspot_rows = connection.execute(
        "WITH scoped_nodes AS ("
        f"SELECT n.* FROM nodes n {hotspot_where}"
        "), profile_edges AS ("
        f"SELECT src, dst FROM edge_relations WHERE kind IN ({marks}) "
        "AND confidence IN ('exact', 'high')"
        "), node_metrics AS ("
        "SELECT node_id, sum(fan_in) AS fan_in, sum(fan_out) AS fan_out, "
        "sum(heuristic_edges) AS heuristic_edges, sum(direct_tests) AS direct_test_count FROM ("
        "SELECT e.dst AS node_id, count(*) AS fan_in, 0 AS fan_out, 0 AS heuristic_edges, "
        "0 AS direct_tests FROM profile_edges e JOIN scoped_nodes n ON n.id = e.dst GROUP BY e.dst "
        "UNION ALL "
        "SELECT e.src AS node_id, 0 AS fan_in, count(*) AS fan_out, 0 AS heuristic_edges, "
        "0 AS direct_tests FROM profile_edges e JOIN scoped_nodes n ON n.id = e.src GROUP BY e.src "
        "UNION ALL "
        "SELECT e.dst AS node_id, 0 AS fan_in, 0 AS fan_out, count(*) AS heuristic_edges, "
        "0 AS direct_tests FROM edge_relations e JOIN scoped_nodes n ON n.id = e.dst "
        "WHERE e.confidence = 'heuristic' GROUP BY e.dst "
        "UNION ALL "
        "SELECT e.src AS node_id, 0 AS fan_in, 0 AS fan_out, count(*) AS heuristic_edges, "
        "0 AS direct_tests FROM edge_relations e JOIN scoped_nodes n ON n.id = e.src "
        "WHERE e.confidence = 'heuristic' AND e.src != e.dst GROUP BY e.src "
        "UNION ALL "
        "SELECT e.dst AS node_id, 0 AS fan_in, 0 AS fan_out, 0 AS heuristic_edges, "
        "count(*) AS direct_tests FROM edge_relations e JOIN scoped_nodes n ON n.id = e.dst "
        "WHERE e.kind = 'tests' AND e.confidence IN ('exact', 'high') GROUP BY e.dst"
        ") GROUP BY node_id"
        ") SELECT n.*, coalesce(m.fan_in, 0) AS fan_in, coalesce(m.fan_out, 0) AS fan_out, "
        "coalesce(m.heuristic_edges, 0) AS heuristic_edges, "
        "coalesce(m.direct_test_count, 0) AS direct_test_count "
        "FROM scoped_nodes n LEFT JOIN node_metrics m ON m.node_id = n.id "
        "ORDER BY fan_in DESC, fan_out DESC, n.path, n.line LIMIT ?",
        (*scope_values, *edge_kinds, limit + 1),
    ).fetchall()
    hotspots: list[JsonDict] = []
    for row in hotspot_rows[:limit]:
        direct_test_count = int(row["direct_test_count"])
        hotspots.append(
            {
                **_node_summary(row),
                "fan_in": int(row["fan_in"]),
                "fan_out": int(row["fan_out"]),
                "heuristic_edges": int(row["heuristic_edges"]),
                "direct_test_count": direct_test_count,
                "directly_untested": direct_test_count == 0,
            }
        )

    module_scope_sql = ""
    module_scope_values: tuple[object, ...] = ()
    for prefix in (component, path_prefix):
        if prefix:
            source_clause, source_values = _directory_scope_sql(prefix, "s")
            destination_clause, destination_values = _directory_scope_sql(prefix, "d")
            module_scope_sql += f" AND ({source_clause} OR {destination_clause})"
            module_scope_values += (*source_values, *destination_values)
    cycle_scope_sql = ""
    if source_class == "production":
        cycle_scope_sql += " AND s.is_test = 0 AND d.is_test = 0"
    elif source_class == "test":
        cycle_scope_sql += " AND s.is_test = 1 AND d.is_test = 1"
    boundary_rows = connection.execute(
        f"SELECT e.kind, e.path, e.line, e.evidence, e.confidence, "
        "s.path AS src_path, d.path AS dst_path, s.is_test AS src_is_test, "
        "d.is_test AS dst_is_test, s.qualname AS src_qualname, "
        "d.qualname AS dst_qualname FROM edge_relations e "
        "JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst "
        f"WHERE e.kind IN ({marks}) AND e.confidence IN ('exact', 'high') " + module_scope_sql + " "
        "ORDER BY e.path, e.line, e.id",
        (*edge_kinds, *module_scope_values),
    ).fetchall()
    boundaries: list[JsonDict] = []
    boundary_counts: Counter[tuple[str, str]] = Counter()
    boundary_evidence_truncated = False
    for row in boundary_rows:
        if source_class == "production" and (bool(row["src_is_test"]) or bool(row["dst_is_test"])):
            continue
        if source_class == "test" and not (bool(row["src_is_test"]) or bool(row["dst_is_test"])):
            continue
        source_component = _component(str(row["src_path"]))
        target_component = _component(str(row["dst_path"]))
        if source_component == target_component:
            continue
        if component and not (
            _matches_directory(str(row["src_path"]), component)
            or _matches_directory(str(row["dst_path"]), component)
        ):
            continue
        if path_prefix and not (
            _matches_directory(str(row["src_path"]), path_prefix)
            or _matches_directory(str(row["dst_path"]), path_prefix)
        ):
            continue
        boundary_counts[(source_component, target_component)] += 1
        if len(boundaries) < limit:
            boundaries.append(
                {
                    "source_component": source_component,
                    "target_component": target_component,
                    "kind": str(row["kind"]),
                    "path": str(row["path"]),
                    "line": int(row["line"]),
                    "evidence": str(row["evidence"]),
                    "confidence": str(row["confidence"]),
                }
            )
        else:
            boundary_evidence_truncated = True

    module_edges = connection.execute(
        "SELECT s.qualname, d.qualname, s.path, d.path FROM edge_relations e "
        "JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst "
        "WHERE e.kind = 'imports' AND e.confidence IN ('exact', 'high') "
        "AND s.kind = 'module' AND d.kind = 'module'" + cycle_scope_sql,
    ).fetchall()
    graph: dict[str, set[str]] = {}
    module_paths: dict[str, str] = {}
    for row in module_edges:
        source = str(row[0])
        target = str(row[1])
        module_paths[source] = str(row[2])
        module_paths[target] = str(row[3])
        graph.setdefault(source, set()).add(target)
        graph.setdefault(target, set())
    all_cycles, _all_cycles_truncated = _strong_components(graph, len(graph))

    def cycle_intersects_scope(cycle: list[str]) -> bool:
        if component is None and path_prefix is None:
            return True
        return any(
            (component is None or _matches_directory(module_paths[module], component))
            and (path_prefix is None or _matches_directory(module_paths[module], path_prefix))
            for module in cycle
        )

    scoped_cycles = [cycle for cycle in all_cycles if cycle_intersects_scope(cycle)]
    cycles = scoped_cycles[:limit]
    cycles_truncated = len(scoped_cycles) > limit

    return {
        "scope": {
            "component": component,
            "path_prefix": path_prefix,
            "source_class": source_class or "any",
            "profile": profile,
        },
        "topology": {
            "node_count": len(node_rows),
            "node_kinds": dict(sorted(kind_counts.items())),
            "components": [
                {"component": name, "node_count": count}
                for name, count in component_counts.most_common(limit)
            ],
            "component_count": len(component_counts),
        },
        "hotspots": hotspots,
        "hotspots_truncated": len(hotspot_rows) > limit,
        "boundary_counts": [
            {"source": source, "target": target, "edge_count": count}
            for (source, target), count in boundary_counts.most_common(limit)
        ],
        "boundary_evidence": boundaries,
        "boundaries_truncated": boundary_evidence_truncated,
        "dependency_cycles": [
            {
                "module_count": len(cycle),
                "modules": cycle[:limit],
                "modules_truncated": len(cycle) > limit,
            }
            for cycle in cycles
        ],
        "dependency_cycles_truncated": cycles_truncated,
    }


__all__ = ["architecture_overview", "validate_overview_scope"]
