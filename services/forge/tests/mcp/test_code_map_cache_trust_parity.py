"""Fail-closed Code Map incremental-cache database-trust parity."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Literal

import pytest
from support.code_map_parity import (
    _connection,
    _count_extractions,
    json_list,
    json_object,
    payload_object,
)

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.index_model import discover_source_files


def test_incremental_cache_is_disabled_without_explicit_reuse_source(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(root, tmp_path / "clean.sqlite", force=True)

    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]


def test_incremental_cache_ignores_whole_index_schema_metadata_change(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    with _connection(canonical) as connection:
        connection.execute("UPDATE metadata SET value='next' WHERE key='schema_version'")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "schema.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == []


@pytest.mark.parametrize("field", ["extraction_version", "language"])
def test_incremental_cache_version_or_language_mismatch_is_a_miss(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with _connection(canonical) as connection:
        if field == "extraction_version":
            connection.execute(
                "UPDATE file_extractions SET extraction_version='obsolete' WHERE path=?",
                (target,),
            )
        else:
            connection.execute(
                "UPDATE file_extractions SET language='javascript' WHERE path=?",
                (target,),
            )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / f"{field}.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == [target]


@pytest.mark.parametrize("defect", ["malformed", "hash", "oversized"])
def test_incremental_cache_invalid_row_is_an_independent_miss(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    defect: str,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with _connection(canonical) as connection:
        if defect == "malformed":
            connection.execute("UPDATE file_extractions SET payload='{' WHERE path=?", (target,))
            connection.execute(
                "UPDATE file_extractions SET payload_bytes=1, payload_digest=? WHERE path=?",
                (hashlib.sha256(b"{").hexdigest(), target),
            )
        elif defect == "hash":
            connection.execute(
                "UPDATE file_extractions SET payload_digest=? WHERE path=?",
                ("0" * 64, target),
            )
        else:
            payload = "x" * (index_cache.MAX_PAYLOAD_BYTES + 1)
            connection.execute(
                "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=? "
                "WHERE path=?",
                (
                    payload,
                    len(payload),
                    hashlib.sha256(payload.encode()).hexdigest(),
                    target,
                ),
            )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / f"{defect}.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == [target]


@pytest.mark.parametrize("delta, admitted", [(-1, False), (0, True), (1, True)])
def test_incremental_cache_payload_bound_is_exact_and_omits_overflow(
    full_repo: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    delta: int,
    admitted: bool,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache, index_extract

    root, _canonical = full_repo
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    source = root / target
    content = source.read_bytes()
    extraction = index_extract.extract_file(
        source,
        root,
        hashlib.sha256(content).hexdigest(),
        len(content.splitlines()),
    )
    payload_size = index_cache.encode(extraction)[2]
    monkeypatch.setattr(index_cache, "MAX_PAYLOAD_BYTES", payload_size + delta)

    rows = index_cache.rows((extraction,), "test-version")

    assert bool(rows) is admitted


@pytest.mark.parametrize("sidecar", ["-wal", "-shm", "-journal"])
def test_incremental_cache_rejects_database_with_sidecar(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sidecar: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    Path(f"{canonical}{sidecar}").write_bytes(b"untrusted sidecar")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root, tmp_path / f"sidecar{sidecar}.sqlite", force=True, reuse_database=canonical
    )

    assert extracted == sorted(
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    )


def test_incremental_cache_binds_validation_and_read_to_opened_inode(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    replacement = tmp_path / "replacement.sqlite"
    replacement.write_bytes(b"not sqlite")
    os.link(canonical, tmp_path / "opened-inode.sqlite")
    original_open = index_cache.os.open
    replaced = False

    def replace_path_after_secure_open(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        nonlocal replaced
        descriptor = original_open(path, flags, mode, dir_fd=dir_fd)
        if Path(os.fsdecode(path)) == canonical and not replaced:
            replaced = True
            os.replace(replacement, canonical)
        return descriptor

    monkeypatch.setattr(index_cache.os, "open", replace_path_after_secure_open)
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(root, tmp_path / "inode.sqlite", force=True, reuse_database=canonical)

    assert extracted == sorted(
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    )


def test_incremental_cache_rejects_symlink_reuse_database(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    symlink = tmp_path / "reuse.sqlite"
    symlink.symlink_to(canonical)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with _connection(canonical) as connection:
        version = str(
            connection.execute(
                "SELECT extraction_version FROM file_extractions WHERE path=?", (target,)
            ).fetchone()[0]
        )
    content = (root / target).read_bytes()

    assert (
        index_cache.load(
            symlink,
            root=root,
            candidates={
                target: (
                    hashlib.sha256(content).hexdigest(),
                    "python",
                    len(content.splitlines()),
                    False,
                    False,
                )
            },
            extraction_version=version,
        )
        == {}
    )


@pytest.mark.parametrize("mutation", ["node", "python_ir", "typescript_ir"])
def test_incremental_cache_cross_language_observations_are_independent_misses(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with _connection(canonical) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", (target,)
        ).fetchone()[0]
        parsed = payload_object(payload)
        if mutation == "node":
            nodes = json_list(parsed["nodes"], "nodes")
            node0 = json_object(nodes[0], "node")
            node0["language"] = "javascript"
            parsed["nodes"] = nodes
        elif mutation == "python_ir":
            parsed["language"] = "javascript"
            connection.execute(
                "UPDATE file_extractions SET language='javascript' WHERE path=?", (target,)
            )
        else:
            parsed["typescript_imports"] = [[1, "./foreign"]]
        mutated = json.dumps(
            parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        connection.execute(
            "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=? WHERE path=?",
            (mutated, len(mutated), hashlib.sha256(mutated).hexdigest(), target),
        )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root, tmp_path / f"language-{mutation}.sqlite", force=True, reuse_database=canonical
    )

    assert extracted == [target]


def test_incremental_cache_invalid_database_reuses_nothing(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _canonical = full_repo
    invalid = tmp_path / "invalid.sqlite"
    invalid.write_bytes(b"not sqlite")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "rebuilt.sqlite",
        force=True,
        reuse_database=invalid,
    )

    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]


def test_incremental_cache_oversized_database_is_rejected_before_sqlite_open(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, _canonical = full_repo
    oversized = tmp_path / "oversized.sqlite"
    with oversized.open("wb") as stream:
        stream.truncate(index_cache.MAX_DATABASE_BYTES + 1)
    original_connect = sqlite3.connect

    def connect(
        database: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        timeout: float = 5.0,
        detect_types: int = 0,
        isolation_level: Literal["DEFERRED", "EXCLUSIVE", "IMMEDIATE"] | None = "DEFERRED",
        check_same_thread: bool = True,
        factory: type[sqlite3.Connection] | None = None,
        cached_statements: int = 128,
        uri: bool = False,
    ) -> sqlite3.Connection:
        if str(database).startswith(oversized.as_uri()):
            raise AssertionError("oversized cache must be rejected before SQLite open")
        return original_connect(
            database,
            timeout=timeout,
            detect_types=detect_types,
            isolation_level=isolation_level,
            check_same_thread=check_same_thread,
            factory=sqlite3.Connection if factory is None else factory,
            cached_statements=cached_statements,
            uri=uri,
        )

    monkeypatch.setattr(index_cache.sqlite3, "connect", connect)
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "rebuilt.sqlite",
        force=True,
        reuse_database=oversized,
    )

    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]
