"""Code Map conservative nested-call and symlink parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _query, _write

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue


def _objects(value: JsonValue) -> list[JsonObject]:
    return require_json_objects(value, field="Code Map result")


def _string(value: JsonValue) -> str:
    assert isinstance(value, str)
    return value


def _integer(value: JsonValue) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


def test_nested_calls_and_source_symlinks_remain_conservative(
    sample_repo: tuple[Path, Path], tmp_path: Path
) -> None:
    root, database = sample_repo
    _write(
        root,
        "packages/sdk/nested.py",
        (
            "def outer():\n    def nested(stub, request):\n"
            "        return stub.Ping(request)\n    return nested\n"
        ),
    )
    index_builder.build(root, database)
    result = _query(database, "outer")
    assert "calls_rpc" not in {_string(edge["kind"]) for edge in _objects(result["edges"])}
    symlink_root = tmp_path / "symlink-repo"
    (symlink_root / "packages").mkdir(parents=True)
    outside = tmp_path / "outside.py"
    outside.write_text("def leaked():\n    return 'secret'\n", encoding="utf-8")
    (symlink_root / "packages" / "leaked.py").symlink_to(outside)
    built = index_builder.build(symlink_root, symlink_root / ".cache" / "code-map.sqlite")
    assert _integer(built["files"]) == 0 and _integer(built["nodes"]) == 0
