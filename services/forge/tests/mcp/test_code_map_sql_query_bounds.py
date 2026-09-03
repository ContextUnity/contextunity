"""SQL projection and response-bound tests for Code Map queries."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

import pytest
from support.code_map_current_query_bounds import json_object


def test_doctor_batches_rpc_evidence_for_a_large_projection(
    tmp_path: Path,
) -> None:
    """Doctor must not repeat graph traversals once for every sampled RPC."""
    from contextunity.forge.workspace.code_map import index_builder, index_queries

    methods = "\n".join(f"  rpc Method{number} (Request) returns (Reply);" for number in range(32))
    source = tmp_path / "packages/core/protos/demo.proto"
    source.parent.mkdir(parents=True)
    source.write_text(
        'syntax = "proto3";\n'
        "service Demo {\n"
        f"{methods}\n"
        "}\n"
        "message Request {}\n"
        "message Reply {}\n",
        encoding="utf-8",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    statements: list[str] = []
    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(statements.append)
        result = index_queries.doctor(connection, limit=32, detail=True)

    classifications = result["rpc_classifications"]
    assert isinstance(classifications, list)
    diagnostic_counts = json_object(result["diagnostic_counts"], "diagnostic_counts")
    assert len(classifications) == 32
    assert diagnostic_counts["rpc_classifications"] == 32
    rpc_projection_statements = [
        statement for statement in statements if "WITH rpc_probe AS" in statement
    ]
    assert len(rpc_projection_statements) == 1
    edge_projection_statements = [
        statement for statement in statements if "edge_relations" in statement
    ]
    assert edge_projection_statements == rpc_projection_statements
    assert "JOIN edge_relations" in rpc_projection_statements[0]
    assert "LIMIT 33" in rpc_projection_statements[0]


@pytest.mark.parametrize("operation", ["impact", "explain"])
def test_selector_candidates_are_limited_before_ambiguous_query_response(
    tmp_path: Path, operation: Literal["impact", "explain"]
) -> None:
    """Ambiguous selectors keep an exact count without fetching every candidate."""
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.code_map.index_query_impact import explain, impact

    for number in range(17):
        source = tmp_path / "services" / "demo" / f"candidate_{number:02d}.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("def duplicate() -> None:\n    return None\n", encoding="utf-8")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    statements: list[str] = []
    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(statements.append)
        if operation == "impact":
            result = impact(connection, "function:duplicate", limit=2)
        else:
            result = explain(connection, "function:duplicate", limit=2)

    resolution = json_object(result["resolution"], "resolution")
    assert resolution["status"] == "ambiguous"
    assert resolution["candidate_count"] == 17
    candidates = resolution["candidates"]
    assert isinstance(candidates, list)
    assert len(candidates) == 2
    selector_statements = [
        statement
        for statement in statements
        if "FROM nodes WHERE kind IN ('function', 'test')" in statement
        and "COUNT(*)" not in statement
    ]
    assert selector_statements
    assert all("LIMIT 3" in statement for statement in selector_statements)
    assert any("COUNT(*)" in statement for statement in statements)
