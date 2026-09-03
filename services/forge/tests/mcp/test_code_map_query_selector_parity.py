"""Public Code Map selector, ambiguity, and neighbor parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection, _write

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import (
    require_json_object,
    require_json_objects,
)
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def require_json_mapping(value: JsonValue, *, field: str) -> JsonObject:
    return require_json_object(value, field=field)


def test_neighbors_do_not_expand_high_degree_hubs(tmp_path: Path) -> None:
    _write(tmp_path, "packages/core/src/demo/core.py", "def shared():\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/src/demo/start.py",
        "from demo.core import shared\n\ndef start():\n    return shared()\n",
    )
    for number in range(140):
        _write(
            tmp_path,
            f"services/demo/src/demo/consumer_{number}.py",
            "from demo.core import shared\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with _connection(database) as connection:
        result = index_queries.neighbors(
            connection,
            "file:services/demo/src/demo/start.py",
            depth=3,
            limit=100,
        )

    paths = {str(node["path"]) for node in require_json_objects(result["nodes"], field="nodes")}
    assert not any("consumer_" in path for path in paths)
    assert result["suppressed_hubs"]


def test_traversals_fail_closed_on_ambiguous_selectors(sample_repo: tuple[Path, Path]) -> None:
    root, database = sample_repo
    _write(
        root,
        "packages/core/protos/other.proto",
        "service OtherService { rpc Ping (PingRequest) returns (PingReply); }",
    )
    index_builder.build(root, database)
    with _connection(database) as connection:
        ambiguous = index_queries.neighbors(connection, "rpc:Ping", limit=10)
        qualified = index_queries.neighbors(connection, "rpc:DemoService.Ping", limit=10)
        path = index_queries.find_path(connection, "rpc:Ping", "handler:Ping")
    ambiguous_resolution = require_json_mapping(
        ambiguous["resolution"], field="ambiguous resolution"
    )
    qualified_resolution = require_json_mapping(
        qualified["resolution"], field="qualified resolution"
    )
    start_resolution = require_json_mapping(path["start_resolution"], field="start resolution")
    assert ambiguous_resolution["status"] == "ambiguous"
    assert ambiguous_resolution["candidate_count"] == 2
    assert ambiguous["nodes"] == [] and ambiguous["edges"] == []
    assert qualified_resolution["status"] == "resolved" and qualified["nodes"]
    assert path["found"] is False and start_resolution["status"] == "ambiguous"


def test_package_qualified_rpc_selectors_preserve_ambiguous_call_evidence(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/alpha/protos/service.proto",
        "package alpha; service Store { rpc Get (GetRequest) returns (GetReply); }",
    )
    _write(
        tmp_path,
        "packages/beta/protos/service.proto",
        "package beta; service Store { rpc Get (GetRequest) returns (GetReply); }",
    )
    _write(
        tmp_path,
        "services/demo/src/demo/runtime.py",
        """
            class StoreHandler:
                def Get(self, request, context):
                    return request

            def call(stub, request):
                return stub.Get(request)
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        qualified = index_queries.neighbors(connection, "rpc:alpha.Store.Get", limit=10)
        abbreviated = index_queries.neighbors(connection, "rpc:Store.Get", limit=10)
        guessed_edges = connection.execute(
            "SELECT kind FROM edges WHERE kind IN ('calls_rpc', 'handles')"
        ).fetchall()
    qualified_resolution = require_json_mapping(
        qualified["resolution"], field="qualified resolution"
    )
    abbreviated_resolution = require_json_mapping(
        abbreviated["resolution"], field="abbreviated resolution"
    )
    candidates = require_json_objects(qualified_resolution["candidates"], field="candidates")
    assert qualified_resolution["status"] == "resolved"
    assert candidates[0]["qualname"] == "alpha.Store.Get"
    assert abbreviated_resolution["status"] == "ambiguous"
    assert guessed_edges == []


def test_query_ranks_semantic_edges_before_bounded_limit(tmp_path: Path) -> None:
    ranked = tmp_path / "ranked"
    _write(ranked, "services/demo/target.py", "def target():\n    return 1\n")
    _write(
        ranked,
        "services/demo/caller.py",
        "from services.demo.target import target\n\ndef run():\n    return target()\n",
    )
    for index in range(12):
        _write(
            ranked,
            f"services/demo/import_{index}.py",
            "from services.demo.target import target\nVALUE = target\n",
        )
    database = ranked / ".cache" / "code-map.sqlite"
    index_builder.build(ranked, database)
    with _connection(database) as connection:
        result = index_queries.neighbors(
            connection,
            "function:target",
            direction="in",
            limit=9,
        )
    edges = require_json_objects(result["edges"], field="edges")
    assert len(edges) <= 9
    assert any(edge["kind"] == "calls" for edge in edges)
