"""Staged Code Map validation and atomic publication primitives."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path

from contextunity.core.logging import get_contextunit_logger
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.jobs.errors import ForgeJobHandlerError

from . import index_build, index_inventory
from .index_model import (
    corpus_hash,
    discover_source_files,
    worktree_fingerprint,
)
from .index_schema import SCHEMA_VERSION

logger = get_contextunit_logger(__name__)
MAX_CODE_MAP_ARTIFACTS = 256


def _inventory_metadata(inventory: JsonDict) -> tuple[str, str] | None:
    """Normalize one builder inventory for exact staged-metadata comparison."""
    digest = inventory.get("digest")
    counts = inventory.get("counts")
    if not isinstance(digest, str) or not is_json_dict(counts):
        return None
    return digest, json.dumps(counts, sort_keys=True, separators=(",", ":"))


def current_corpus_hash(root: Path) -> str:
    inventory = discover_source_files(root)
    return corpus_hash(root, inventory.paths)


def database_metadata(path: Path, key: str) -> str | None:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as connection, connection:
        row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row is not None else None


def _fsync_file(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def durably_unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    fsync_directory(path.parent)


def restore_backup(backup: Path, target: Path) -> None:
    """Retain the last good artifact until its restoration is durable."""
    restore = target.with_name(f".{target.name}.rollback")
    durably_unlink(restore)
    os.link(backup, restore)
    fsync_directory(target.parent)
    restore.replace(target)
    _fsync_file(target)
    fsync_directory(target.parent)
    durably_unlink(backup)


def terminal_cleanup(path: Path) -> None:
    try:
        durably_unlink(path)
    except OSError:
        logger.warning("Deferred terminal Code Map artifact cleanup: %s", path.name)


def refresh_artifacts(cache_dir: Path, *, job_id: str | None = None) -> list[Path]:
    """Enumerate disposable refresh databases without an unbounded directory scan."""
    prefix = f".code-map.{job_id}." if job_id is not None else ".code-map."
    candidates: list[Path] = []
    try:
        with os.scandir(cache_dir) as entries:
            for entry in entries:
                if not entry.name.startswith(prefix) or not entry.name.endswith(".sqlite"):
                    continue
                candidates.append(Path(entry.path))
                if len(candidates) > MAX_CODE_MAP_ARTIFACTS:
                    raise ForgeJobHandlerError("code_map_artifact_limit", retryable=False)
    except OSError as error:
        raise ForgeJobHandlerError("code_map_storage_invalid", retryable=False) from error
    return sorted(candidates)


def validate_staged_code_map(
    connection: sqlite3.Connection,
    *,
    root: Path,
    build_result: Mapping[str, object],
) -> None:
    """Reject staged databases that do not match their bounded publication commitments."""
    integrity = connection.execute("PRAGMA integrity_check").fetchone()
    if integrity is None or str(integrity[0]).lower() != "ok":
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    try:
        index_inventory.validate_canonical_schema(connection)
    except (sqlite3.Error, ValueError):
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    staged_metadata = {
        str(row[0]): str(row[1]) for row in connection.execute("SELECT key, value FROM metadata")
    }
    expected = {
        "schema_version": SCHEMA_VERSION,
        "index_version": index_inventory.INDEX_VERSION,
        "extraction_version": str(build_result.get("extraction_version", "")),
        "root": str(root),
        "worktree_fingerprint": worktree_fingerprint(root) or "",
        "corpus_hash": str(build_result.get("corpus_hash", "")),
        index_inventory.PUBLICATION_COMMITMENT_METADATA_KEY: str(
            build_result.get("publication_commitment", "")
        ),
    }
    expected_inventory = build_result.get("expected_semantic_inventory")
    expected_persisted_inventory = build_result.get("persisted_semantic_inventory")
    expected_file_extraction_inventory = build_result.get("file_extraction_inventory")
    expected_search_projection_inventory = build_result.get("search_projection_inventory")
    expected_extraction_version = build_result.get("extraction_version")
    if (
        not is_json_dict(expected_inventory)
        or not is_json_dict(expected_persisted_inventory)
        or not is_json_dict(expected_file_extraction_inventory)
        or not is_json_dict(expected_search_projection_inventory)
        or not isinstance(expected_extraction_version, str)
        or len(expected_extraction_version) != 12
        or any(character not in "0123456789abcdef" for character in expected_extraction_version)
    ):
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    semantic_metadata = _inventory_metadata(expected_persisted_inventory)
    file_extraction_metadata = _inventory_metadata(expected_file_extraction_inventory)
    if semantic_metadata is None or file_extraction_metadata is None:
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    semantic_digest, semantic_counts = semantic_metadata
    file_extraction_digest, file_extraction_counts = file_extraction_metadata
    search_digest = expected_search_projection_inventory.get("digest")
    search_count = expected_search_projection_inventory.get("count")
    if not isinstance(search_digest, str) or type(search_count) is not int or search_count < 0:
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)
    expected.update(
        {
            index_inventory.SEMANTIC_INVENTORY_DIGEST_METADATA_KEY: semantic_digest,
            index_inventory.SEMANTIC_INVENTORY_COUNTS_METADATA_KEY: semantic_counts,
            index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY: file_extraction_digest,
            index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY: file_extraction_counts,
            index_inventory.SEARCH_PROJECTION_DIGEST_METADATA_KEY: search_digest,
            index_inventory.SEARCH_PROJECTION_COUNT_METADATA_KEY: str(search_count),
        }
    )
    if (
        not expected["corpus_hash"]
        or any(staged_metadata.get(key) != value for key, value in expected.items())
        or current_corpus_hash(root) != expected["corpus_hash"]
        or expected_inventory != index_inventory.semantic_inventory(connection)
        or expected_file_extraction_inventory
        != index_inventory.file_extraction_inventory(
            connection,
            extraction_version=expected_extraction_version,
        )
        or expected_search_projection_inventory
        != index_inventory.search_projection_inventory(connection)
        or not index_inventory.persisted_inventory_metadata_valid(connection)
    ):
        raise ForgeJobHandlerError("invalid_code_map", retryable=False)


def build_code_map(
    root: Path,
    database: Path,
    *,
    reuse_database: Path | None = None,
    build: Callable[..., Mapping[str, object]] | None = None,
) -> Mapping[str, object]:
    """Route every disposable build through one canonical publisher seam."""
    if build is None:
        return index_build.build(
            root,
            database,
            force=True,
            reuse_database=reuse_database,
        )
    return build(root, database, force=True, reuse_database=reuse_database)


def build_validate_and_publish_code_map(
    root: Path,
    temporary: Path,
    target: Path,
    *,
    build: Callable[..., Mapping[str, object]] | None = None,
    claim_guard: Callable[[], None],
    publish: Callable[[str], None] | None = None,
) -> str:
    """Build a disposable database and publish it only after validation and fencing."""
    durably_unlink(temporary)
    try:
        from contextunity.forge.config import get_config

        reuse_database = target if get_config().code_map_cache_reuse_enabled else None
        result = build_code_map(
            root,
            temporary,
            reuse_database=reuse_database,
            build=build,
        )
        result_code = str(result.get("status", "rebuilt"))
        if result_code not in {"rebuilt", "unchanged"}:
            raise ForgeJobHandlerError("invalid_build_result", retryable=False)
        try:
            with (
                closing(sqlite3.connect(f"file:{temporary}?mode=rw", uri=True)) as connection,
                connection,
            ):
                validate_staged_code_map(connection, root=root, build_result=result)
        except sqlite3.DatabaseError as error:
            raise ForgeJobHandlerError("invalid_code_map", retryable=False) from error
        claim_guard()
        _fsync_file(temporary)
        if publish is None:
            temporary.replace(target)
            fsync_directory(target.parent)
        else:
            publish(result_code)
        return result_code
    except BaseException:
        durably_unlink(temporary)
        raise
