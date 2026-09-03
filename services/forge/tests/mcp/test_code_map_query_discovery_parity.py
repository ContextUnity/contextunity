"""Term-query and discovery-validation parity."""

from __future__ import annotations

from support.code_map_parity import _connection

from contextunity.forge.workspace.code_map import index_queries


def test_query_deduplicates_bounded_literal_terms() -> None:
    with _connection(":memory:") as connection:
        connection.executescript(
            "CREATE TABLE nodes ("
            "id TEXT, kind TEXT, name TEXT, qualname TEXT, path TEXT, line INTEGER, "
            "is_test INTEGER, language TEXT, generated INTEGER, details TEXT);"
            "CREATE TABLE edges ("
            "id INTEGER PRIMARY KEY, src TEXT, dst TEXT, kind TEXT, path TEXT, line INTEGER, "
            "evidence TEXT, confidence TEXT, occurrence_count INTEGER);"
            "CREATE VIEW edge_relations AS "
            "SELECT id, src, dst, kind, path, line, evidence, confidence FROM edges"
        )
        connection.execute(
            "INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "node:one",
                "function",
                "target",
                "demo.target",
                "packages/core/demo.py",
                1,
                0,
                "python",
                0,
                "{}",
            ),
        )

        result = index_queries.query(connection, "target target")

    assert result["terms"] == ["target"]
