"""Build, inventory, and source-discovery Code Map parity."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from pathlib import Path

import pytest
from contextunity.core.types import is_object_dict
from support.code_map_parity import _connection, _query, _write

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_model import (
    discover_source_files,
    is_eligible_relative_source,
)
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects
from contextunity.forge.workspace.code_map.index_sources import (
    is_generated_path,
    is_test_path,
)
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)


def test_build_status_and_vertical_slice_match_legacy_contract(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo

    first = index_builder.build(root, database)
    second = index_builder.build(root, database)
    result = _query(database, "Ping", with_rationale=True)
    with _connection(database) as connection:
        status = index_queries.status(connection)

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")

    assert first["status"] == "rebuilt"
    assert first["files"] == 5
    assert first["rpcs"] == 2
    assert second["status"] == "unchanged"
    assert first["corpus_hash"] == second["corpus_hash"]
    assert len(str(status["index_version"])) == 12
    edges = require_json_objects(result["edges"], field="edges")
    nodes = require_json_objects(result["nodes"], field="nodes")
    edge_kinds: set[str] = set()
    for edge in edges:
        kind = edge["kind"]
        assert isinstance(kind, str)
        edge_kinds.add(kind)
    assert edge_kinds >= {"calls_rpc", "handles", "tests"}
    assert all(node["path"] and node["line"] for node in nodes)
    rationale = result["rationale_query"]
    assert is_object_dict(rationale)
    assert rationale["verify_authority"] is True
    assert "Ping" in str(rationale["query"])


def test_builder_rejects_missing_source_roots(tmp_path: Path) -> None:
    with pytest.raises(
        LocalEvidenceInvalidArgumentError, match="packages, services, extensions, or tests"
    ):
        index_builder.build(tmp_path, tmp_path / ".cache" / "code-map.sqlite")


def test_source_discovery_prunes_noise_without_using_recursive_glob(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(tmp_path, "packages/core/live.py", "def live(): return True")
    _write(tmp_path, "tests/integration/test_live.py", "def test_live(): return True")
    _write(
        tmp_path,
        "tests/fixtures/phase3/documentation_sources/demo.proto",
        'syntax = "proto3"; service Fixture {}',
    )
    _write(tmp_path, "packages/core/node_modules/dependency.py", "def ignored(): return True")
    _write(tmp_path, "services/demo/vendor/library.py", "def ignored(): return True")
    _write(tmp_path, "services/demo/pnpm-lock.yaml", "lockfileVersion: 9")

    def reject_recursive_glob(*_args: object, **_kwargs: object) -> list[Path]:
        raise AssertionError("source discovery must prune before recursive enumeration")

    monkeypatch.setattr(Path, "rglob", reject_recursive_glob)
    inventory = discover_source_files(tmp_path)

    assert [path.relative_to(tmp_path).as_posix() for path in inventory.paths] == [
        "packages/core/live.py",
        "tests/integration/test_live.py",
    ]
    assert inventory.excluded_files == 1
    assert inventory.pruned_directories == 2


def test_source_discovery_and_hash_enforce_capacity_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import index_model

    _write(tmp_path, "packages/core/one.py", "VALUE = '1234'\n")
    _write(tmp_path, "packages/core/two.py", "VALUE = '5678'\n")
    monkeypatch.setattr(index_model, "MAX_SOURCE_FILES", 1)
    with pytest.raises(LocalEvidenceUnavailableError, match="inventory exceeds"):
        discover_source_files(tmp_path)

    monkeypatch.setattr(index_model, "MAX_SOURCE_FILES", 10)
    inventory = discover_source_files(tmp_path)
    monkeypatch.setattr(index_model, "MAX_SOURCE_BYTES", 4)
    with pytest.raises(LocalEvidenceUnavailableError, match="corpus exceeds"):
        index_model.corpus_hash(tmp_path, inventory.paths)


def test_source_discovery_fails_closed_on_walk_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_model

    _write(tmp_path, "packages/core/live.py", "def live(): return True")

    def failing_walk(
        _root: str,
        topdown: bool = True,
        onerror: Callable[[OSError], object] | None = None,
        followlinks: bool = False,
    ) -> list[tuple[str, list[str], list[str]]]:
        assert topdown is True
        assert followlinks is False
        assert onerror is not None
        onerror(PermissionError("private subtree"))
        return []

    monkeypatch.setattr(index_model.os, "walk", failing_walk)

    with pytest.raises(LocalEvidenceUnavailableError, match="source tree"):
        discover_source_files(tmp_path)


def test_ignored_artifact_changes_do_not_invalidate_the_corpus(tmp_path: Path) -> None:
    _write(tmp_path, "packages/core/live.py", "def live(): return True")
    _write(tmp_path, "packages/core/node_modules/dependency.py", "VALUE = 1")
    database = tmp_path / ".cache" / "code-map.sqlite"

    first = index_builder.build(tmp_path, database)
    _write(tmp_path, "packages/core/node_modules/dependency.py", "VALUE = 2")
    second = index_builder.build(tmp_path, database)

    assert first["status"] == "rebuilt"
    assert second["status"] == "unchanged"
    assert first["corpus_hash"] == second["corpus_hash"]


def test_build_uses_snapshot_source_info_without_staged_file_digest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The build persists facts captured during descriptor-safe snapshot copying."""
    import contextunity.forge.workspace.code_map.index_build as index_build
    import contextunity.forge.workspace.source_snapshot as snapshot_module
    from contextunity.forge.workspace.source_snapshot import SourceSnapshot

    _write(tmp_path, "packages/core/line.py", "first\nsecond\n")
    _write(tmp_path, "services/demo/final.py", "only line")
    database = tmp_path / ".cache" / "code-map.sqlite"
    observed: dict[str, tuple[str, int]] = {}
    original_snapshot = index_build.source_snapshot

    @contextmanager
    def record_snapshot(
        root: Path,
        relative_paths: Iterable[str],
        *,
        cache_dir: Path,
        max_files: int,
        max_file_bytes: int,
        max_total_bytes: int,
    ) -> Generator[SourceSnapshot]:
        with original_snapshot(
            root,
            relative_paths,
            cache_dir=cache_dir,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
        ) as snapshot:
            observed.update(
                {
                    relative: (info.digest, info.lines)
                    for relative, info in snapshot.source_info.items()
                }
            )
            yield snapshot

    def reject_staged_file_digest(
        _path: Path, *, check: Callable[[], None] | None = None
    ) -> tuple[str, int]:
        raise AssertionError("build must use SourceSnapshot.source_info")

    monkeypatch.setattr(index_build, "source_snapshot", record_snapshot)
    monkeypatch.setattr(snapshot_module, "file_digest", reject_staged_file_digest)

    first = index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        first_rows = list(connection.execute("SELECT path, digest FROM files ORDER BY path"))
    second = index_builder.build(tmp_path, database)
    with _connection(database) as connection:
        second_rows = list(connection.execute("SELECT path, digest FROM files ORDER BY path"))

    assert first["status"] == "rebuilt"
    assert second["status"] == "unchanged"
    assert first["corpus_hash"] == second["corpus_hash"]
    assert first_rows == second_rows
    assert first_rows == [(relative, facts[0]) for relative, facts in sorted(observed.items())]


def test_force_rebuilds_persist_identical_edge_order(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
) -> None:
    root, _database = full_repo
    first_database = tmp_path / "first.sqlite"
    second_database = tmp_path / "second.sqlite"
    index_builder.build(root, first_database, force=True)
    index_builder.build(root, second_database, force=True)

    def persisted_edges(database: Path) -> list[tuple[object, ...]]:
        with _connection(database) as connection:
            return [
                tuple(row)
                for row in connection.execute(
                    "SELECT id, src, dst, kind, path, line, evidence, confidence "
                    "FROM edge_relations ORDER BY id"
                )
            ]

    assert persisted_edges(first_database) == persisted_edges(second_database)


def test_source_classification_covers_pytest_suffix_and_generated_stubs() -> None:
    assert is_test_path("tests/integration/test_runtime.py") is True
    assert is_test_path("services/demo/check_test.py") is True
    assert is_test_path("services/demo/check_test.pyi") is True
    assert is_generated_path("packages/core/demo_pb2.pyi") is True
    assert is_generated_path("packages/core/demo_pb2_grpc.pyi") is True
    assert is_eligible_relative_source("tests/integration/test_runtime.py") is True
    assert (
        is_eligible_relative_source("tests/fixtures/phase3/documentation_sources/demo.proto")
        is False
    )
    assert is_eligible_relative_source("tests/fixtures/phase3/models.real-llm.yml") is False
    assert is_eligible_relative_source("tests/fixtures/phase3/test_phase3_fixtures_seed.py") is True
