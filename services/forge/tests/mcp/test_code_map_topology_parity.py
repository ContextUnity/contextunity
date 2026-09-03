"""Code Map topology parity for modules, RPCs, and evidence slices."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection, _query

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


def test_modules_components_calls_proto_and_slice_evidence_match_legacy_contract(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    build = index_builder.build(root, database)
    ping = _query(database, "Ping")
    helpers = _query(database, "normalize")
    with _connection(database) as connection:
        slice_result = index_queries.slice_rpc(connection, "rpc:Ping")
        unwired = index_queries.unwired(connection)
    assert _object(build["languages"]) == {
        "proto": 2,
        "python": 4,
        "toml": 1,
        "typescript": 2,
        "yaml": 1,
    }
    assert {_string(edge["kind"]) for edge in _objects(ping["edges"])} >= {
        "request_type",
        "response_type",
        "belongs_to_service",
    }
    assert {_string(edge["kind"]) for edge in _objects(helpers["edges"])} >= {"imports", "calls"}
    assert any(
        _string(node["kind"]) == "component" and _string(node["name"]) == "contextunity-sdk"
        for node in _objects(helpers["nodes"])
    )
    assert _boolean(slice_result["complete"]) is True
    groups = _object(slice_result["groups"])
    assert {_string(node["name"]) for node in _objects(groups["config"])} == {"STRICT_GATE"}
    assert {_string(node["name"]) for node in _objects(groups["permissions"])} == {"brain:read"}
    assert {_string(node["name"]) for node in _objects(groups["tests"])} == {"test_ping"}
    assert _objects(unwired["rpcs"]) == []
