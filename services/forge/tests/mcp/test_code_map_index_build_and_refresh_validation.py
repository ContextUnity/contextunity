from __future__ import annotations

import ast
from pathlib import Path

from contextunity.forge.workspace import checkpoint_admission, code_map_operations
from contextunity.forge.workspace.code_map import index_queries


def test_query_shards_do_not_import_the_compatibility_facade() -> None:
    """Keep compatibility imports at public boundaries, never inside query owners."""
    shard_dir = Path(index_queries.__file__).parent
    offenders: list[str] = []
    for shard_path in sorted(shard_dir.glob("index_query_*.py")):
        tree = ast.parse(shard_path.read_text(encoding="utf-8"), filename=str(shard_path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            direct_facade_import = node.level == 1 and node.module == "index_queries"
            package_facade_import = (
                node.level == 1
                and node.module is None
                and any(alias.name == "index_queries" for alias in node.names)
            )
            if direct_facade_import or package_facade_import:
                offenders.append(shard_path.name)
    assert offenders == []


def test_changed_set_and_refresh_owners_do_not_form_a_code_map_facade_cycle() -> None:
    """Keep the query owner on leaf changed-set and refresh dependencies."""

    def imported_modules(path: Path) -> set[tuple[int, str]]:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        return {
            (node.level, node.module or "")
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        }

    assert (1, "checkpoint_admission") not in imported_modules(Path(code_map_operations.__file__))
    assert (1, "code_map_service") not in imported_modules(Path(checkpoint_admission.__file__))
