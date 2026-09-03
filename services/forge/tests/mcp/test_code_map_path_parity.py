"""Code Map ranked path-query parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _object(value: JsonValue) -> JsonObject:
    assert isinstance(value, dict)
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


def test_path_profile_returns_deterministic_ranking_evidence(full_repo: tuple[Path, Path]) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    with _connection(database) as connection:
        result = index_queries.find_path(
            connection, "function:do_ping", "handler:Ping", profile="contract"
        )
    assert _boolean(result["found"]) is True
    ranking = _object(result["ranking"])
    assert _string(ranking["profile"]) == "contract"
    assert _strings(ranking["edge_kinds"]) == ["calls_rpc", "handles"]
    assert _string(ranking["confidence"]) == "exact"
    assert _boolean(ranking["heuristics_used"]) is False
