"""Incremental Code Map cache reuse parity."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from support.code_map_parity import _connection, _count_extractions, _projection, _write

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.index_model import discover_source_files


@dataclass(frozen=True)
class _CacheReuseParityCase:
    name: str
    mutate: Callable[[Path], None]
    expected_warm_extractions: tuple[str, ...]
    removed_path: str | None = None
    expected_imports: tuple[tuple[str, str], ...] = ()


def _leave_sources_unchanged(_root: Path) -> None:
    return None


def _edit_helper(root: Path) -> None:
    _write(
        root,
        "packages/sdk/src/contextunity/sdk/helpers.py",
        "def normalize(value):\n    return str(value)\n",
    )


def _rename_helper(root: Path) -> None:
    (root / "packages/sdk/src/contextunity/sdk/helpers.py").unlink()
    _write(
        root,
        "packages/sdk/src/contextunity/sdk/renamed_helpers.py",
        "def normalize(value):\n    return value\n",
    )


def _relink_typescript_import(root: Path) -> None:
    _write(root, "extensions/rag/ui/api.ts", "export const newName = () => 1\n")


_CACHE_REUSE_PARITY_CASES = (
    _CacheReuseParityCase("unchanged", _leave_sources_unchanged, ()),
    _CacheReuseParityCase(
        "changed",
        _edit_helper,
        ("packages/sdk/src/contextunity/sdk/helpers.py",),
    ),
    _CacheReuseParityCase(
        "removed",
        _rename_helper,
        ("packages/sdk/src/contextunity/sdk/renamed_helpers.py",),
        removed_path="packages/sdk/src/contextunity/sdk/helpers.py",
    ),
    _CacheReuseParityCase(
        "relinked",
        _relink_typescript_import,
        ("extensions/rag/ui/api.ts",),
        expected_imports=(("module:extensions/rag/ui/page.ts", "module:extensions/rag/ui/api.ts"),),
    ),
)


@pytest.mark.parametrize("case", _CACHE_REUSE_PARITY_CASES, ids=lambda case: case.name)
def test_cold_and_warm_rebuilds_preserve_cache_reuse_parity(
    full_repo: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    case: _CacheReuseParityCase,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    case.mutate(root)
    cache_dir = canonical.parent
    cold = cache_dir / f"{case.name}-cold.sqlite"
    warm = cache_dir / f"{case.name}-warm.sqlite"

    with monkeypatch.context() as cold_patch:
        cold_extracted, _reset = _count_extractions(cold_patch)
        index_builder.build(root, cold, force=True, reuse_database=cache_dir / "missing.sqlite")
    with monkeypatch.context() as warm_patch:
        warm_extracted, _reset = _count_extractions(warm_patch)
        index_builder.build(root, warm, force=True, reuse_database=canonical)

    assert cold_extracted == sorted(
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    )
    assert warm_extracted == list(case.expected_warm_extractions)
    assert _projection(cold) == _projection(warm)
    if case.removed_path is not None:
        with _connection(warm) as connection:
            paths = {row[0] for row in connection.execute("SELECT path FROM file_extractions")}
        assert case.removed_path not in paths
    if case.expected_imports:
        with _connection(warm) as connection:
            imports = list(
                connection.execute(
                    "SELECT src, dst FROM edge_relations "
                    "WHERE kind='imports' AND src='module:extensions/rag/ui/page.ts' "
                    "ORDER BY src, dst"
                )
            )
        assert imports == list(case.expected_imports)
