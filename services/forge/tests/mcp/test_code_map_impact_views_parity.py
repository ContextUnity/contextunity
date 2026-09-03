"""Code Map impact traversal, neighbors, and view parity."""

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


def _integer(value: JsonValue) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


def _boolean(value: JsonValue) -> bool:
    assert isinstance(value, bool)
    return value


def _strings(value: JsonValue) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_impact_neighbors_views_and_contextunity_analysis_match_legacy_contract(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    with _connection(database) as connection:
        impact = index_queries.impact(connection, "function:normalize", depth=2)
        neighbors = index_queries.neighbors(connection, "module:contextunity.sdk.helpers")
        summary = index_queries.impact(
            connection, "function:normalize", depth=2, limit=2, view="summary", profile="contract"
        )
        paths = index_queries.impact(
            connection, "function:normalize", depth=2, view="paths-only", profile="release"
        )
    levels = _objects(impact["levels"])
    analysis = _object(impact["analysis"])
    assert [_integer(level["depth"]) for level in levels] == [0, 1, 2]
    assert "do_ping" in {_string(node["name"]) for node in _objects(levels[1]["nodes"])}
    assert _string(analysis["profile"]) == "runtime"
    assert _string(analysis["risk_level"]) == "medium"
    assert _strings(analysis["reasons"]) == ["transitive downstream impact reaches depth 2"]
    assert _strings(analysis["recommended_gates"]) == ["affected-tests", "focused-tests"]
    assert _string(_objects(analysis["evidence"])[0]["kind"]) == "calls"
    assert _boolean(neighbors["truncated"]) is False and "imports" in {
        _string(edge["kind"]) for edge in _objects(neighbors["edges"])
    }
    assert (
        _string(summary["mode"]) == "summary"
        and _boolean(summary["truncated"]) is True
        and _integer(summary["node_count"]) == 2
    )
    assert _objects(summary["levels"])[1]["paths"] == [
        "packages/sdk/src/contextunity/sdk/client.py"
    ]
    assert (
        _object(summary["edge_kinds"]) == {"calls": 1}
        and _string(_object(summary["analysis"])["risk_level"]) == "high"
    )
    assert _string(paths["mode"]) == "paths-only" and _boolean(paths["truncated"]) is False
    assert _strings(paths["paths"]) == [
        "packages/sdk/src/contextunity/sdk/client.py",
        "packages/sdk/src/contextunity/sdk/helpers.py",
        "services/demo/tests/test_handler.py",
    ]
    assert _strings(_object(paths["analysis"])["recommended_gates"]) == [
        "affected-tests",
        "focused-tests",
        "release-gate",
    ]
