from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from contextunity.core.types import is_json_dict
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace.code_map import index_builder


def test_graph_analysis_is_read_only_bounded_and_allowlisted(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map_analysis import analyze_graph
    from contextunity.forge.workspace.exceptions import (
        LocalEvidenceInvalidArgumentError,
        LocalEvidenceUnavailableError,
    )

    write_test_file(tmp_path, "services/demo/runtime.py", "def target() -> int:\n    return 1\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        before = int(connection.execute("SELECT count(*) FROM nodes").fetchone()[0])
        result = analyze_graph(
            connection,
            "SELECT kind, count(*) AS total FROM nodes GROUP BY kind ORDER BY total DESC",
            limit=10,
        )
        assert is_json_dict(result)
        assert result["columns"] == ["kind", "total"]
        row_count = result["row_count"]
        query_digest = result["query_digest"]
        assert isinstance(row_count, int)
        assert row_count >= 1
        assert isinstance(query_digest, str)
        assert len(query_digest) == 64
        assert int(connection.execute("SELECT count(*) FROM nodes").fetchone()[0]) == before
        recursive = analyze_graph(
            connection,
            "WITH RECURSIVE numbers(n) AS (VALUES(1) UNION ALL "
            "SELECT n + 1 FROM numbers WHERE n < 3) SELECT n FROM numbers",
            limit=10,
        )
        assert is_json_dict(recursive)
        assert recursive["rows"] == [[1], [2], [3]]

        for rejected in (
            "DELETE FROM nodes",
            "PRAGMA table_info(nodes)",
            "SELECT * FROM sqlite_master",
            "SELECT random() FROM nodes",
            "SELECT * FROM nodes; SELECT * FROM edges",
            "SELECT group_concat(kind) AS kinds FROM nodes",
            "SELECT GROUP_CONCAT ( kind, '|' ) AS kinds FROM nodes",
            "WITH aggregates AS (SELECT group_concat(kind) AS kinds FROM nodes) "
            "SELECT kinds FROM aggregates",
        ):
            with pytest.raises(LocalEvidenceInvalidArgumentError):
                analyze_graph(connection, rejected, limit=10)

        bounded = analyze_graph(connection, "SELECT id FROM nodes ORDER BY id", limit=1)
        assert is_json_dict(bounded)
        bounded_count = bounded["row_count"]
        assert isinstance(bounded_count, int)
        assert bounded_count == 1
        assert bounded["truncated"] is True
        with pytest.raises(LocalEvidenceUnavailableError, match="execution budget"):
            analyze_graph(
                connection,
                "WITH RECURSIVE forever(n) AS (VALUES(1) UNION ALL "
                "SELECT n + 1 FROM forever) SELECT sum(n) FROM forever",
                limit=10,
            )
