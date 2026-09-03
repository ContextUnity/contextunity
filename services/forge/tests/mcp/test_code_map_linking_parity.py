"""Code Map Python-linking and re-export parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection, _write

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import (
    require_json_object,
    require_json_objects,
)
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _object(value: JsonValue) -> JsonObject:
    return require_json_object(value, field="Code Map result")


def _objects(value: JsonValue) -> list[JsonObject]:
    return require_json_objects(value, field="Code Map result")


def _string(value: JsonValue) -> str:
    assert isinstance(value, str)
    return value


def test_unproven_client_receiver_names_do_not_invent_calls(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/core/src/demo/client.py",
        (
            "class BrainClient:\n    async def get_cell(self): return None\n\n"
            "class RareClient:\n    async def rare(self): return None\n"
        ),
    )
    _write(
        tmp_path,
        "services/forge/src/demo/callers.py",
        (
            "class Client: pass\n\n"
            "async def by_service_name(brain): return await brain.get_cell()\n"
            "async def by_client_name(something_client): "
            "return await something_client.rare()\n"
            "async def by_short_type(value: Client): return await value.get_cell()\n"
        ),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        rows = connection.execute(
            "SELECT src, dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%callers.py%'"
        ).fetchall()
    assert rows == []


def test_explicit_package_reexports_resolve_typed_receiver_test_edges(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/demo/src/demo/impl.py",
        "class Service:\n    async def invoke(self): return None\n",
    )
    _write(
        tmp_path,
        "packages/demo/src/demo/public/__init__.py",
        "from ..impl import Service as PublicService\n",
    )
    _write(tmp_path, "packages/demo/src/demo/__init__.py", "from .public import PublicService\n")
    _write(
        tmp_path,
        "packages/demo/tests/test_service.py",
        (
            "from demo import PublicService\n\n"
            "async def _invoke(service: PublicService):\n    await service.invoke()\n\n"
            "async def test_invoke():\n    await _invoke(PublicService())\n"
        ),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        rows = connection.execute(
            "SELECT src, dst, kind, confidence FROM edge_relations "
            "WHERE (src LIKE '%test_service.py%' OR src LIKE '%demo/__init__.py%') "
            "ORDER BY src, dst, kind"
        ).fetchall()
    assert any(
        src.endswith(":_invoke")
        and dst.endswith(":Service.invoke")
        and kind == "tests"
        and confidence == "exact"
        for src, dst, kind, confidence in rows
    )
    assert any(
        src.endswith(":test_invoke") and dst.endswith(":_invoke") and kind == "calls"
        for src, dst, kind, _confidence in rows
    )


def test_function_local_imports_link_exact_calls_and_helper_test_evidence(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map import index_extract, index_python_links

    _write(
        tmp_path,
        "services/forge/src/contextunity/forge/workspace/code_map/index_extract.py",
        Path(index_extract.__file__).read_text(encoding="utf-8"),
    )
    _write(
        tmp_path,
        "services/forge/src/contextunity/forge/workspace/code_map/index_python_links.py",
        Path(index_python_links.__file__).read_text(encoding="utf-8"),
    )
    _write(tmp_path, "services/demo/runtime.py", "def target() -> int:\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        (
            "def _helper() -> int:\n    from services.demo.runtime import target\n"
            "    return target()\n\ndef test_target_through_helper() -> None:\n"
            "    assert _helper() == 1\n"
        ),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with _connection(database) as connection:
        link_edges = connection.execute(
            "SELECT src, dst, kind, confidence FROM edge_relations "
            "WHERE src LIKE '%index_extract.py%' AND dst LIKE '%index_python_links.py%'"
        ).fetchall()
        helper_edges = connection.execute(
            "SELECT src, dst, kind, confidence FROM edge_relations "
            "WHERE src LIKE '%test_runtime.py%' OR dst LIKE '%test_runtime.py%' "
            "ORDER BY src, dst, kind"
        ).fetchall()
        inspection = index_queries.inspect_symbol(connection, "function:target", limit=20)
    assert any(
        src.endswith(":link")
        and dst.endswith(":link_python")
        and kind == "calls"
        and confidence == "exact"
        for src, dst, kind, confidence in link_edges
    )
    assert any(
        src.endswith(":_helper")
        and dst.endswith(":target")
        and kind == "tests"
        and confidence == "exact"
        for src, dst, kind, confidence in helper_edges
    )
    assert [_string(item["name"]) for item in _objects(inspection["tests"])] == ["_helper"]
    assert [
        _string(_object(item["test"])["name"]) for item in _objects(inspection["indirect_tests"])
    ] == ["test_target_through_helper"]


def test_package_reexports_fail_closed_for_ambiguous_cyclic_and_dynamic_targets(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "packages/demo/src/left.py", "class Service:\n    def run(self): pass\n")
    _write(tmp_path, "packages/demo/src/right.py", "class Service:\n    def run(self): pass\n")
    _write(
        tmp_path,
        "packages/demo/src/facade/__init__.py",
        "from left import Service\nfrom right import Service\n",
    )
    _write(tmp_path, "packages/demo/src/cycle_a/__init__.py", "from cycle_b import Service\n")
    _write(tmp_path, "packages/demo/src/cycle_b/__init__.py", "from cycle_a import Service\n")
    _write(tmp_path, "packages/demo/src/wildcard/__init__.py", "from left import *\n")
    _write(tmp_path, "packages/demo/src/missing/__init__.py", "from nowhere import Service\n")
    _write(
        tmp_path,
        "packages/demo/src/dynamic/__init__.py",
        "from importlib import import_module\nService = import_module('left').Service\n",
    )
    _write(
        tmp_path, "packages/demo/src/nested/__init__.py", "if True:\n    from left import Service\n"
    )
    _write(
        tmp_path,
        "services/demo/src/callers.py",
        (
            "from facade import Service\n"
            "from cycle_a import Service as CyclicService\n"
            "from wildcard import Service as WildcardService\n"
            "from missing import Service as MissingService\n"
            "from dynamic import Service as DynamicService\n"
            "from nested import Service as NestedService\n\n"
            "def ambiguous(value: Service): value.run()\n"
            "def cyclic(value: CyclicService): value.run()\n"
            "def wildcard(value: WildcardService): value.run()\n"
            "def missing(value: MissingService): value.run()\n"
            "def dynamic(value: DynamicService): value.run()\n"
            "def nested(value: NestedService): value.run()\n"
        ),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        rows = connection.execute(
            "SELECT src, dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%callers.py%'"
        ).fetchall()
    assert rows == []


def test_local_symbol_shadows_reexport_and_initializer_change_relinks_cache(tmp_path: Path) -> None:
    _write(tmp_path, "packages/demo/src/left.py", "class Service:\n    def run(self): pass\n")
    _write(tmp_path, "packages/demo/src/right.py", "class Service:\n    def run(self): pass\n")
    initializer = "packages/demo/src/facade/__init__.py"
    _write(
        tmp_path,
        initializer,
        "from left import Service\n\nclass Service:\n    def run(self): pass\n",
    )
    _write(
        tmp_path,
        "services/demo/src/caller.py",
        "from facade import Service\n\ndef call(value: Service): value.run()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        first_target = connection.execute(
            "SELECT dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%caller.py%'"
        ).fetchone()
    assert first_target is not None and "facade/__init__.py" in first_target[0]
    _write(tmp_path, initializer, "from right import Service\n")
    result = index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        second_target = connection.execute(
            "SELECT dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%caller.py%'"
        ).fetchone()
    assert result["status"] == "rebuilt"
    assert second_target is not None and "right.py" in second_target[0]
