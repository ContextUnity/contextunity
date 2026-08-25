"""Bounded topology projections for Code Map overview."""

from __future__ import annotations

import json
import sqlite3

from .code_map.index_types import JsonObject, parse_json_object
from .exceptions import LocalEvidenceInvariantError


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


def overview_topology(
    connection: sqlite3.Connection,
    *,
    where: str,
    scope_values: list[object],
    limit: int,
) -> JsonObject:
    """Return exact aggregate topology and a bounded component sample."""
    aggregate = connection.execute(
        "SELECT coalesce(sum(kind_count), 0) AS node_count, "
        "coalesce(json_group_object(kind, kind_count), '{}') "
        "AS node_kinds FROM ("
        f"SELECT kind, count(*) AS kind_count FROM nodes n {where} GROUP BY kind"
        ")",
        scope_values,
    ).fetchone()
    if aggregate is None or type(aggregate[0]) is not int or aggregate[0] < 0:
        raise LocalEvidenceInvariantError("Code Map topology node count is invalid")
    try:
        node_kinds = parse_json_object(str(aggregate[1]))
    except (json.JSONDecodeError, TypeError) as error:
        raise LocalEvidenceInvariantError("Code Map topology kind counts are invalid") from error
    component = _component_sql("n")
    component_rows = connection.execute(
        "SELECT component, count(*) AS node_count FROM ("
        f"SELECT {component} AS component FROM nodes n {where}"
        ") GROUP BY component ORDER BY node_count DESC, component LIMIT ?",
        (*scope_values, limit),
    ).fetchall()
    component_count = connection.execute(
        "SELECT count(*) FROM ("
        f"SELECT {component} AS component FROM nodes n {where} GROUP BY component"
        ")",
        scope_values,
    ).fetchone()
    if component_count is None or type(component_count[0]) is not int or component_count[0] < 0:
        raise LocalEvidenceInvariantError("Code Map topology component count is invalid")
    return {
        "node_count": aggregate[0],
        "node_kinds": node_kinds,
        "components": [
            {"component": str(row[0]), "node_count": int(row[1])} for row in component_rows
        ],
        "component_count": component_count[0],
    }


__all__ = ["overview_topology"]
