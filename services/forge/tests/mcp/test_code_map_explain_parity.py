"""Code Map composed explain-query parity."""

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


def test_explain_composes_exact_ownership_boundaries_and_impact(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    with _connection(database) as connection:
        result = index_queries.explain(
            connection, "function:Ping", depth=2, limit=20, profile="release"
        )
    assert _strings(result["composed_from"]) == ["impact", "neighbors", "slice"]
    assert _string(_objects(result["ownership"])[0]["kind"]) == "component"
    assert {_string(item["kind"]) for item in _objects(result["boundaries"])} == {
        "reads_config",
        "uses_permission",
    }
    assert {"config", "security"} <= set(
        _strings(_object(_object(result["impact"])["analysis"])["affected_categories"])
    )
    assert _string(result["confidence"]) == "exact" and _boolean(result["heuristics_used"]) is False
