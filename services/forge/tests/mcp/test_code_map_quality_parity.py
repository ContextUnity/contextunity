"""Code Map edge-quality multiplicity parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection, _write

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _object(value: JsonValue) -> JsonObject:
    assert isinstance(value, dict)
    return value


def _integer(value: JsonValue) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


def test_quality_uses_raw_edge_occurrence_multiplicity(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/src/demo/relations.py",
        "def shared(): return 1\ndef start(): shared(); shared()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        doctor = index_queries.doctor(connection, detail=True)
        quality = _object(_object(doctor["quality"])["edges"])
        occurrence_count = connection.execute(
            "SELECT occurrence_count FROM edges WHERE kind = 'calls'"
        ).fetchone()
    assert occurrence_count is not None and occurrence_count[0] == 2
    assert _integer(quality["total"]) == _integer(quality["unique_relations"]) + 1
    assert _integer(quality["repeated_relations"]) == 1
