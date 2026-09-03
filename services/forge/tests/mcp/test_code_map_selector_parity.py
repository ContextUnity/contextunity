"""Code Map file-selector expansion parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection, _write

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _object(value: JsonValue) -> JsonObject:
    assert isinstance(value, dict)
    return value


def _objects(value: JsonValue) -> list[JsonObject]:
    return require_json_objects(value, field="Code Map result")


def _string(value: JsonValue) -> str:
    assert isinstance(value, str)
    return value


def _boolean(value: JsonValue) -> bool:
    assert isinstance(value, bool)
    return value


def _strings(value: JsonValue) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_file_selectors_expand_to_symbols_tests_and_callers(tmp_path: Path) -> None:
    _write(tmp_path, "services/demo/src/demo/target.py", "def target():\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/tests/test_target.py",
        "from demo.target import target\n\ndef test_target():\n    assert target() == 1\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        impact = index_queries.impact(
            connection,
            "file:services/demo/src/demo/target.py",
            depth=2,
            limit=30,
            view="paths-only",
        )
        neighbors = index_queries.neighbors(
            connection, "file:services/demo/src/demo/target.py", depth=2, limit=30
        )
        evidence_slice = index_queries.slice_evidence(
            connection, "file:services/demo/src/demo/target.py", limit=30
        )
    assert "services/demo/tests/test_target.py" in _strings(impact["paths"])
    assert any(_string(node["kind"]) == "test" for node in _objects(neighbors["nodes"]))
    assert (
        _objects(_object(evidence_slice["groups"])["tests"])
        and _boolean(evidence_slice["complete"]) is True
    )
