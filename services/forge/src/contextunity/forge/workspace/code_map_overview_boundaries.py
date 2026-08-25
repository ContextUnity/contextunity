"""Bounded cross-component boundary projections for Code Map overview."""

from __future__ import annotations

import sqlite3

from contextunity.core.types import JsonDict


def _directory_scope_sql(prefix: str, alias: str) -> tuple[str, list[object]]:
    escape = chr(92)
    escaped = (
        prefix.replace(escape, escape * 2).replace("%", f"{escape}%").replace("_", f"{escape}_")
    )
    return (
        f"({alias}.path = ? OR {alias}.path LIKE ? ESCAPE '{escape}')",
        [prefix, f"{escaped}/%"],
    )


def _component_sql(alias: str) -> str:
    """Return the stable two-path-segment component expression for one node alias."""
    first_separator = f"instr({alias}.path, '/')"
    remainder = f"substr({alias}.path, {first_separator} + 1)"
    second_separator = f"instr({remainder}, '/')"
    return (
        "CASE "
        f"WHEN {first_separator} = 0 THEN {alias}.path "
        f"WHEN {second_separator} = 0 THEN {alias}.path "
        f"ELSE substr({alias}.path, 1, {first_separator} + {second_separator} - 1) END"
    )


def _eligible_boundaries_sql(
    *,
    edge_kinds: tuple[str, ...],
    component: str | None,
    path_prefix: str | None,
    source_class: str | None,
) -> tuple[str, tuple[object, ...]]:
    edge_marks = ",".join("?" for _ in edge_kinds)
    clauses = [f"e.kind IN ({edge_marks})", "e.confidence IN ('exact', 'high')"]
    values: list[object] = [*edge_kinds]
    for prefix in (component, path_prefix):
        if prefix is None:
            continue
        source_scope, source_values = _directory_scope_sql(prefix, "s")
        target_scope, target_values = _directory_scope_sql(prefix, "d")
        clauses.append(f"({source_scope} OR {target_scope})")
        values.extend([*source_values, *target_values])
    if source_class == "production":
        clauses.append("s.is_test = 0 AND d.is_test = 0")
    elif source_class == "test":
        clauses.append("(s.is_test = 1 OR d.is_test = 1)")
    source_component = _component_sql("s")
    target_component = _component_sql("d")
    return (
        "WITH eligible AS ("
        "SELECT e.id, e.kind, e.path AS edge_path, e.line, e.evidence, e.confidence, "
        f"{source_component} AS source_component, {target_component} AS target_component "
        "FROM edge_relations e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst "
        f"WHERE {' AND '.join(clauses)}"
        "), cross_component AS ("
        "SELECT * FROM eligible WHERE source_component != target_component"
        ") ",
        tuple(values),
    )


def overview_boundaries(
    connection: sqlite3.Connection,
    *,
    edge_kinds: tuple[str, ...],
    component: str | None,
    path_prefix: str | None,
    source_class: str | None,
    limit: int,
) -> tuple[list[JsonDict], list[JsonDict], bool]:
    """Return aggregate and sampled cross-component evidence without full materialization."""
    sql, values = _eligible_boundaries_sql(
        edge_kinds=edge_kinds,
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
    )
    count_rows = connection.execute(
        sql
        + ", grouped AS ("
        "SELECT source_component, target_component, count(*) AS edge_count "
        "FROM cross_component GROUP BY source_component, target_component"
        "), first_rows AS ("
        "SELECT source_component, target_component, edge_path, line, id, "
        "ROW_NUMBER() OVER (PARTITION BY source_component, target_component "
        "ORDER BY edge_path, line, id) AS relation_rank FROM cross_component"
        ") SELECT grouped.source_component, grouped.target_component, grouped.edge_count "
        "FROM grouped JOIN first_rows ON first_rows.source_component = grouped.source_component "
        "AND first_rows.target_component = grouped.target_component "
        "AND first_rows.relation_rank = 1 "
        "ORDER BY grouped.edge_count DESC, first_rows.edge_path, first_rows.line, "
        "first_rows.id LIMIT ?",
        (*values, limit),
    ).fetchall()
    evidence_rows = connection.execute(
        sql
        + "SELECT kind, edge_path, line, evidence, confidence, source_component, target_component "
        "FROM cross_component ORDER BY edge_path, line, id LIMIT ?",
        (*values, limit + 1),
    ).fetchall()
    boundary_counts: list[JsonDict] = [
        {
            "source": str(row["source_component"]),
            "target": str(row["target_component"]),
            "edge_count": int(row["edge_count"]),
        }
        for row in count_rows
    ]
    boundaries: list[JsonDict] = [
        {
            "source_component": str(row["source_component"]),
            "target_component": str(row["target_component"]),
            "kind": str(row["kind"]),
            "path": str(row["edge_path"]),
            "line": int(row["line"]),
            "evidence": str(row["evidence"]),
            "confidence": str(row["confidence"]),
        }
        for row in evidence_rows[:limit]
    ]
    return boundary_counts, boundaries, len(evidence_rows) > limit


__all__ = ["overview_boundaries"]
