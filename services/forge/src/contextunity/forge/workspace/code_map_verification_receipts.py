"""Code Map receipt validation, durable publication, and snapshot checks."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import asdict
from typing import cast

from . import code_map_currentness
from .code_map import index_inventory
from .code_map_request import QueryRequest
from .code_map_verification_database import (
    RECEIPT_NAME,
    TEMP_RECEIPT_PREFIX,
    DatabaseCommitments,
    DatabaseGeneration,
    VerifiedGeneration,
    database_connection,
    open_cache_directory,
    open_database_file,
    open_owned_file,
)
from .exceptions import LocalEvidenceQueryTimeoutError, LocalEvidenceUnavailableError
from .identity import LocalWorkspace

MAX_RECEIPT_BYTES = 4096
MAX_TEMP_RECEIPTS = 16
MAX_TEMP_SCAN = 128


def _commitments(connection: sqlite3.Connection) -> DatabaseCommitments:
    rows = {
        str(key): str(value)
        for key, value in connection.execute(
            "SELECT key, value FROM metadata WHERE key IN (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "schema_version",
                "index_version",
                "root",
                "corpus_hash",
                "worktree_fingerprint",
                "extraction_version",
                index_inventory.SEMANTIC_INVENTORY_DIGEST_METADATA_KEY,
                index_inventory.SEMANTIC_INVENTORY_COUNTS_METADATA_KEY,
                index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY,
                index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY,
                index_inventory.SEARCH_PROJECTION_DIGEST_METADATA_KEY,
                index_inventory.SEARCH_PROJECTION_COUNT_METADATA_KEY,
                index_inventory.PUBLICATION_COMMITMENT_METADATA_KEY,
            ),
        )
    }
    try:
        return DatabaseCommitments(
            schema_version=rows["schema_version"],
            index_version=rows["index_version"],
            root=rows["root"],
            corpus_hash=rows["corpus_hash"],
            worktree_fingerprint=rows["worktree_fingerprint"],
            extraction_version=rows["extraction_version"],
            semantic_inventory_digest=rows[index_inventory.SEMANTIC_INVENTORY_DIGEST_METADATA_KEY],
            semantic_inventory_counts=rows[index_inventory.SEMANTIC_INVENTORY_COUNTS_METADATA_KEY],
            file_extraction_inventory_digest=rows[
                index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY
            ],
            file_extraction_inventory_counts=rows[
                index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY
            ],
            search_projection_digest=rows[index_inventory.SEARCH_PROJECTION_DIGEST_METADATA_KEY],
            search_projection_count=rows[index_inventory.SEARCH_PROJECTION_COUNT_METADATA_KEY],
            publication_commitment=rows[index_inventory.PUBLICATION_COMMITMENT_METADATA_KEY],
        )
    except KeyError as error:
        raise LocalEvidenceUnavailableError("Code Map commitments are incomplete") from error


def verify_database(
    workspace: LocalWorkspace,
    revision: tuple[str, str],
    generation: DatabaseGeneration,
    *,
    check: Callable[[], None] | None = None,
    request: QueryRequest | None = None,
) -> VerifiedGeneration:
    """Verify one descriptor-bound snapshot against its captured source revision."""
    if check is not None:
        check()
    with database_connection(workspace, expected=generation) as (connection, actual_generation):
        if request is not None:
            request.bind(connection)
            connection.set_progress_handler(request.deadline.progress, 1_000)
        with connection:
            try:
                connection.execute("BEGIN")
                commitments = _commitments(connection)
                verified, _state = code_map_currentness.current_in_snapshot(
                    connection,
                    digest=commitments.corpus_hash
                    if not commitments.worktree_fingerprint
                    else None,
                    version=index_inventory.INDEX_VERSION,
                    root=workspace.root.resolve(),
                    git_fingerprint=commitments.worktree_fingerprint or None,
                    check=check,
                )
                if verified is None:
                    raise LocalEvidenceUnavailableError("Code Map generation is invalid")
                kind, value = revision
                source_current = (
                    commitments.worktree_fingerprint == value
                    if kind == "worktree"
                    else not commitments.worktree_fingerprint and commitments.corpus_hash == value
                )
                if check is not None:
                    check()
                return VerifiedGeneration(
                    workspace.workspace_id, revision, actual_generation, commitments, source_current
                )
            except sqlite3.Error as error:
                if request is not None and request.deadline.progress():
                    raise LocalEvidenceQueryTimeoutError() from error
                raise
            finally:
                if request is not None:
                    connection.set_progress_handler(None, 0)
                    request.unbind(connection)


def secure_index_current(
    workspace: LocalWorkspace,
    *,
    check: Callable[[], None] | None = None,
    progress: Callable[[], int] | None = None,
) -> bool:
    """Evaluate currentness only through the descriptor-bound database snapshot."""
    database = code_map_currentness.index_database(workspace)
    revision_kind, revision = code_map_currentness.source_revision(
        workspace.root, database, check=check
    )
    with database_connection(workspace) as (connection, _generation):
        if progress is not None:
            connection.set_progress_handler(progress, 1_000)
        try:
            with connection:
                connection.execute("BEGIN")
                current, _state = code_map_currentness.current_in_snapshot(
                    connection,
                    digest=revision if revision_kind == "corpus" else None,
                    version=index_inventory.INDEX_VERSION,
                    root=workspace.root.resolve(),
                    git_fingerprint=revision if revision_kind == "worktree" else None,
                    check=check,
                )
                return current is not None
        finally:
            if progress is not None:
                connection.set_progress_handler(None, 0)


def _receipt_from_bytes(
    content: bytes,
    workspace: LocalWorkspace,
    revision: tuple[str, str],
    generation: DatabaseGeneration,
    commitments: DatabaseCommitments,
) -> VerifiedGeneration | None:
    if not content or len(content) > MAX_RECEIPT_BYTES:
        return None
    try:
        decoded: object = json.loads(content)
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if type(decoded) is not dict:
        return None
    receipt = cast(dict[str, object], decoded)
    if set(receipt) != {"commitments", "database", "source_revision"}:
        return None
    database_value, source_value, receipt_commitments = (
        receipt["database"],
        receipt["source_revision"],
        receipt["commitments"],
    )
    if not isinstance(database_value, list):
        return None
    database = cast(list[object], database_value)
    if len(database) != 4 or any(type(value) is not int or value < 0 for value in database):
        return None
    if not isinstance(source_value, list):
        return None
    source = cast(list[object], source_value)
    if (
        len(source) != 2
        or source[0] not in {"worktree", "corpus"}
        or not isinstance(source[1], str)
    ):
        return None
    if not isinstance(receipt_commitments, dict):
        return None
    commitment_values = cast(dict[str, object], receipt_commitments)
    if set(commitment_values) != set(DatabaseCommitments.__dataclass_fields__) or any(
        not isinstance(value, str) for value in commitment_values.values()
    ):
        return None
    try:
        parsed_commitments = DatabaseCommitments(**cast(dict[str, str], commitment_values))
    except (TypeError, ValueError):
        return None
    receipt_generation = DatabaseGeneration(
        cast(int, database[0]),
        cast(int, database[1]),
        cast(int, database[2]),
        cast(int, database[3]),
    )
    receipt_revision = (cast(str, source[0]), source[1])
    if (
        receipt_revision != revision
        or receipt_generation != generation
        or parsed_commitments != commitments
    ):
        return None
    return VerifiedGeneration(
        workspace.workspace_id, receipt_revision, receipt_generation, commitments, True
    )


def _read_receipt(
    directory: int,
    workspace: LocalWorkspace,
    revision: tuple[str, str],
    generation: DatabaseGeneration,
    commitments: DatabaseCommitments,
    *,
    check: Callable[[], None] | None = None,
) -> VerifiedGeneration | None:
    if check is not None:
        check()
    try:
        descriptor = open_owned_file(directory, RECEIPT_NAME, os.O_RDONLY)
    except (FileNotFoundError, OSError, LocalEvidenceUnavailableError):
        return None
    try:
        if check is not None:
            check()
        content = os.read(descriptor, MAX_RECEIPT_BYTES + 1)
    finally:
        os.close(descriptor)
    if check is not None:
        check()
    return _receipt_from_bytes(content, workspace, revision, generation, commitments)


def reuse_receipt(
    workspace: LocalWorkspace,
    directory: int,
    revision: tuple[str, str],
    generation: DatabaseGeneration,
    *,
    check: Callable[[], None] | None = None,
    request: QueryRequest | None = None,
) -> VerifiedGeneration | None:
    """Compare a receipt to commitments from its exact secure DB read snapshot."""
    if check is not None:
        check()
    with database_connection(workspace, expected=generation) as (connection, actual_generation):
        if request is not None:
            request.bind(connection)
            connection.set_progress_handler(request.deadline.progress, 1_000)
        try:
            with connection:
                try:
                    if request is not None:
                        request.deadline.require_remaining()
                    connection.execute("BEGIN")
                    reused = _read_receipt(
                        directory,
                        workspace,
                        revision,
                        actual_generation,
                        _commitments(connection),
                        check=check,
                    )
                    if request is not None:
                        request.deadline.require_remaining()
                    return reused
                except sqlite3.Error as error:
                    if request is not None and request.deadline.progress():
                        raise LocalEvidenceQueryTimeoutError() from error
                    raise
        finally:
            if request is not None:
                connection.set_progress_handler(None, 0)
                request.unbind(connection)


def cleanup_receipt_temps(directory: int, *, check: Callable[[], None] | None = None) -> None:
    """Bound cleanup of crash-left publication artifacts while the verifier lock is held."""
    removed = examined = 0
    with os.scandir(directory) as entries:
        for entry in entries:
            if check is not None:
                check()
            examined += 1
            if examined > MAX_TEMP_SCAN or removed >= MAX_TEMP_RECEIPTS:
                break
            if entry.name.startswith(TEMP_RECEIPT_PREFIX) and entry.is_file(follow_symlinks=False):
                try:
                    os.unlink(entry.name, dir_fd=directory)
                except FileNotFoundError:
                    pass
                else:
                    removed += 1


def _write_all(descriptor: int, content: bytes) -> None:
    """Write the complete bounded receipt payload or fail without publication."""
    offset = 0
    while offset < len(content):
        written = os.write(descriptor, content[offset:])
        if written <= 0:
            raise OSError("receipt write made no progress")
        offset += written


def publish_receipt(
    directory: int, generation: VerifiedGeneration, *, check: Callable[[], None] | None = None
) -> None:
    """Atomically replace one bounded receipt after complete snapshot validation."""
    payload = json.dumps(
        {
            "commitments": asdict(generation.commitments),
            "database": [
                generation.database_generation.device,
                generation.database_generation.inode,
                generation.database_generation.size,
                generation.database_generation.ctime_ns,
            ],
            "source_revision": list(generation.source_revision),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    if len(payload) > MAX_RECEIPT_BYTES:
        return
    temporary, descriptor = f"{TEMP_RECEIPT_PREFIX}{secrets.token_hex(16)}", -1
    try:
        if check is not None:
            check()
        descriptor = open_owned_file(directory, temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        if check is not None:
            check()
        _write_all(descriptor, payload)
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, RECEIPT_NAME, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    except OSError as error:
        raise LocalEvidenceUnavailableError(
            "Unable to publish Code Map verification receipt"
        ) from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


def captured_generation(
    workspace: LocalWorkspace, *, check: Callable[[], None] | None = None
) -> tuple[tuple[str, str], DatabaseGeneration]:
    """Capture source revision and secure SQLite identity before verification."""
    if check is not None:
        check()
    database = code_map_currentness.index_database(workspace)
    directory, descriptor = open_cache_directory(workspace), -1
    try:
        descriptor, generation = open_database_file(directory, None)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory)
    revision = code_map_currentness.source_revision(workspace.root, database, check=check)
    return revision, generation
