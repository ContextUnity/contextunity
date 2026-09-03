"""Code Map changed-path diff-impact parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _object(value: JsonValue) -> JsonObject:
    assert isinstance(value, dict)
    return value


def _objects(value: JsonValue) -> list[JsonObject]:
    return require_json_objects(value, field="Code Map result")


def _integer(value: JsonValue) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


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


def test_diff_impact_aggregates_existing_file_impact_without_heuristics(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    with _connection(database) as connection:
        result = index_queries.diff_impact(
            connection,
            [
                "packages/sdk/src/contextunity/sdk/helpers.py",
                "services/demo/src/contextunity/demo/handler.py",
            ],
            depth=2,
            limit=20,
            profile="release",
        )
    assert (
        _integer(result["changed_path_count"]) == 2 and _integer(result["resolved_path_count"]) == 2
    )
    assert {_string(item["path"]) for item in _objects(result["changes"])} == {
        "packages/sdk/src/contextunity/sdk/helpers.py",
        "services/demo/src/contextunity/demo/handler.py",
    }
    assert {"config", "security", "tests"} <= set(
        _strings(_object(result["analysis"])["affected_categories"])
    )
    assert _boolean(result["heuristics_used"]) is False
