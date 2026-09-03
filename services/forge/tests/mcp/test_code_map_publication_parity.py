"""Code Map publication, lifecycle, and cross-language parity."""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from support.canonical_git import CanonicalGit
from support.code_map_parity import _connection, _projection, _query, _write
from support.workspace_mcp_fixtures import configure_workspace_environment

from contextunity.forge.config import reset_config
from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects
from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _objects(value: JsonValue) -> list[JsonObject]:
    return require_json_objects(value, field="Code Map result")


def _string(value: JsonValue) -> str:
    assert isinstance(value, str)
    return value


def _has_items(value: JsonValue | None) -> bool:
    return isinstance(value, list) and bool(value)


@pytest.mark.asyncio
async def test_typescript_yaml_doctor_and_entrypoint_match_public_code_map_contract(
    full_repo: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import service as workspace_service

    root, database = full_repo
    CanonicalGit.bind(root, monkeypatch)
    configure_workspace_environment(root, monkeypatch)
    _write(root, "services/demo/src/contextunity/demo/broken.py", "def broken(:\n")
    _write(
        root,
        "services/demo/src/contextunity/demo/cli.py",
        "@app.command('serve')\ndef serve():\n    return None\n",
    )
    workspace = workspace_service.current_workspace()
    database = workspace.cache_dir / database.name
    index_builder.build(workspace.root, database)
    mcp = FastMCP("code-map-parity")
    workspace_tools.register(mcp)
    try:
        async with Client(mcp) as client:
            doctor_call = await client.call_tool(
                "code_map_query", {"operation": "doctor", "mode": "audit", "refresh": "never"}
            )
            api_call = await client.call_tool(
                "code_map_query",
                {"operation": "query", "selector": "extensions.rag.ui.api", "refresh": "never"},
            )
            config_call = await client.call_tool(
                "code_map_query",
                {"operation": "query", "selector": "memory.limit", "refresh": "never"},
            )
            serve_call = await client.call_tool(
                "code_map_query", {"operation": "query", "selector": "serve", "refresh": "never"}
            )
    finally:
        reset_config()
    assert doctor_call.structured_content is not None
    assert api_call.structured_content is not None
    assert config_call.structured_content is not None
    assert serve_call.structured_content is not None
    doctor = doctor_call.structured_content["result"]["result"]
    api = api_call.structured_content["result"]["result"]
    config = config_call.structured_content["result"]["result"]
    serve = serve_call.structured_content["result"]["result"]
    assert "imports" in {_string(edge["kind"]) for edge in _objects(api["edges"])}
    assert any(_string(node["kind"]) == "declaration" for node in _objects(config["nodes"]))
    assert _string(_objects(doctor["parse_errors"])[0]["path"]).endswith("broken.py")
    assert "registers" in {_string(edge["kind"]) for edge in _objects(serve["edges"])}


def test_unique_typed_method_and_mcp_registration_are_linked(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/core/src/demo/client.py",
        "class BrainClient:\n    async def get_cell(self):\n        return None\n",
    )
    _write(
        tmp_path,
        "services/forge/src/demo/docs.py",
        (
            "from demo.client import BrainClient\n\nasync def get_doc(brain: BrainClient):\n"
            "    return await brain.get_cell()\n\ndef register(server):\n"
            "    server.tool(name='get_doc')(get_doc)\n"
        ),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        result = index_queries.query(connection, "get_doc", limit=30)
    kinds = {(_string(edge["kind"]), _string(edge["dst"])) for edge in _objects(result["edges"])}
    assert any(kind == "calls" and "BrainClient.get_cell" in dst for kind, dst in kinds)
    assert any(kind == "registers" and dst.endswith(":get_doc") for kind, dst in kinds)


def test_concurrent_explicit_rebuilds_leave_a_complete_code_map(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(index_builder.build, root, database) for _ in range(4)]
        results = [future.result() for future in futures]
    assert all(result["status"] in {"rebuilt", "unchanged"} for result in results)
    with _connection(database) as connection:
        assert index_queries.status(connection)["schema_version"] == SCHEMA_VERSION


def test_force_rebuild_keeps_ten_graph_reads_on_complete_old_snapshot(
    full_repo: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    old_projection = _projection(database)
    with _connection(database) as connection:
        old_corpus_hash = index_queries.status(connection)["corpus_hash"]
    _write(
        root,
        "services/demo/src/contextunity/demo/new_handler.py",
        "def newly_indexed_handler():\n    return 'new'\n",
    )
    publication_ready, release_publication, publication_completed = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )
    original_replace = Path.replace

    def hold_before_real_publication(path: Path, target: Path) -> Path:
        if path != database and Path(target).resolve() == database:
            publication_ready.set()
            assert release_publication.wait(timeout=5), "test did not release staged publication"
            result = original_replace(path, target)
            publication_completed.set()
            return result
        return original_replace(path, target)

    monkeypatch.setattr(Path, "replace", hold_before_real_publication)
    with ThreadPoolExecutor(max_workers=11) as executor:
        rebuild = executor.submit(index_builder.build, root, database, True)
        try:
            assert publication_ready.wait(timeout=5), "force rebuild did not reach real publication"

            def read_old_snapshot(read_number: int) -> tuple[int, JsonObject]:
                with closing(sqlite3.connect(database, timeout=1)) as connection, connection:
                    assert index_queries.status(connection)["corpus_hash"] == old_corpus_hash
                    assert (
                        index_queries.query(connection, "newly_indexed_handler")["selected_count"]
                        == 0
                    )
                    result = (
                        index_queries.impact(connection, "function:normalize", depth=3, limit=100)
                        if read_number % 2
                        else index_queries.neighbors(
                            connection, "module:contextunity.sdk.helpers", depth=2, limit=100
                        )
                    )
                    assert index_queries.status(connection)["corpus_hash"] == old_corpus_hash
                    return read_number, result

            completed_reads = [
                future.result(timeout=5)
                for future in [executor.submit(read_old_snapshot, number) for number in range(10)]
            ]
            assert len(completed_reads) == 10
            assert all(
                _has_items(result.get("nodes")) or _has_items(result.get("levels"))
                for _, result in completed_reads
            )
            assert _projection(database) == old_projection
        finally:
            release_publication.set()
        rebuilt = rebuild.result(timeout=5)
    assert rebuilt["status"] == "rebuilt" and publication_completed.is_set()
    with _connection(database) as connection:
        assert index_queries.status(connection)["schema_version"] == SCHEMA_VERSION
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
    assert _query(database, "newly_indexed_handler")["selected_count"] == 1
