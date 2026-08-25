"""Descriptor-bound, read-only access to persisted Code Map snapshots."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
from collections.abc import Callable
from dataclasses import dataclass

from contextunity.forge.workspace.code_map.index_cache import MAX_DATABASE_BYTES
from contextunity.forge.workspace.code_map.index_inventory import (
    INDEX_VERSION,
    persisted_inventory_metadata_valid,
    validate_canonical_schema,
)
from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION
from contextunity.forge.workspace.contracts import SnapshotFingerprint
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import (
    LocalWorkspace,
    WorkspaceManifest,
    workspace_manifest,
)

DATABASE_NAME = "code-map.sqlite"
_MANIFEST_NAME = "workspace-manifest.json"
_MAX_MANIFEST_BYTES = 8 * 1024
MAX_FILES = 10_000
_CACHE_DIRECTORY_REPLACED_MESSAGE = (
    "Persisted Code Map cache directory was replaced before database read"
)


@dataclass(frozen=True)
class ManifestBinding:
    identity: tuple[int, int]
    encoded: bytes


@dataclass(frozen=True)
class Snapshot:
    workspace: LocalWorkspace
    cache_identity: tuple[int, int]
    manifest: ManifestBinding
    database_identity: tuple[int, int]
    fingerprint: SnapshotFingerprint
    files: dict[str, str]
    nodes: frozenset[str]
    edges: frozenset[str]


_SnapshotDatabase = tuple[int, int, sqlite3.Connection, ManifestBinding]


def unavailable(message: str, error: BaseException | None = None) -> LocalEvidenceUnavailableError:
    result = LocalEvidenceUnavailableError(message)
    if error is not None:
        result.__cause__ = error
    return result


def database_identity_matches(directory: int, descriptor: int) -> bool:
    try:
        named = os.stat(DATABASE_NAME, dir_fd=directory, follow_symlinks=False)
        opened = os.fstat(descriptor)
    except OSError:
        return False
    return (
        stat.S_ISREG(named.st_mode)
        and named.st_uid == os.getuid()
        and named.st_dev == opened.st_dev
        and named.st_ino == opened.st_ino
    )


def cache_directory_identity_matches(workspace: LocalWorkspace, directory: int) -> bool:
    try:
        named = os.stat(workspace.cache_dir, follow_symlinks=False)
        opened = os.fstat(directory)
    except (OSError, LocalEvidenceUnavailableError):
        return False
    return (
        stat.S_ISDIR(named.st_mode)
        and named.st_uid == os.getuid()
        and named.st_dev == opened.st_dev
        and named.st_ino == opened.st_ino
    )


def identity(metadata: os.stat_result) -> tuple[int, int]:
    return metadata.st_dev, metadata.st_ino


def _manifest_payload(manifest: WorkspaceManifest) -> bytes:
    return (
        json.dumps(
            {
                "common_dir": str(manifest.common_dir),
                "common_dir_device": manifest.common_dir_identity.device,
                "common_dir_inode": manifest.common_dir_identity.inode,
                "instance_token": manifest.instance_token,
                "root": str(manifest.root),
                "version": manifest.version,
                "workspace_id": manifest.workspace_id,
            },
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode()


def _read_manifest_binding(directory: int) -> ManifestBinding:
    descriptor = -1
    try:
        descriptor = os.open(
            _MANIFEST_NAME,
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory,
        )
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_nlink != 1
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_size > _MAX_MANIFEST_BYTES
        ):
            raise OSError("workspace manifest is unsafe")
        encoded = os.read(descriptor, _MAX_MANIFEST_BYTES + 1)
        if len(encoded) > _MAX_MANIFEST_BYTES:
            raise OSError("workspace manifest is oversized")
        named = os.stat(_MANIFEST_NAME, dir_fd=directory, follow_symlinks=False)
        if identity(named) != identity(metadata):
            raise OSError("workspace manifest was replaced")
        return ManifestBinding(identity=identity(metadata), encoded=encoded)
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def manifest_binding_matches(directory: int, binding: ManifestBinding) -> bool:
    try:
        current = _read_manifest_binding(directory)
    except OSError:
        return False
    return current == binding


def _close_snapshot_descriptors(directory: int, descriptor: int) -> None:
    if descriptor >= 0:
        os.close(descriptor)
    if directory >= 0:
        os.close(directory)


def open_read_only_database(workspace: LocalWorkspace) -> _SnapshotDatabase:
    directory = -1
    descriptor = -1
    try:
        directory = os.open(
            workspace.cache_dir,
            os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
        directory_metadata = os.fstat(directory)
        if not stat.S_ISDIR(directory_metadata.st_mode) or directory_metadata.st_uid != os.getuid():
            raise OSError("workspace cache directory is unsafe")
        manifest_binding = _read_manifest_binding(directory)
        if manifest_binding.encoded != _manifest_payload(workspace_manifest(workspace)):
            raise unavailable("Persisted Code Map manifest does not match its descriptor read")
        if not manifest_binding_matches(directory, manifest_binding):
            raise unavailable("Persisted Code Map manifest was replaced during validation")
        if not cache_directory_identity_matches(workspace, directory):
            raise unavailable(_CACHE_DIRECTORY_REPLACED_MESSAGE)
        descriptor = os.open(
            DATABASE_NAME,
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory,
        )
        metadata = os.fstat(descriptor)
    except OSError as error:
        _close_snapshot_descriptors(directory, descriptor)
        raise unavailable("Persisted Code Map snapshot is unavailable", error)
    except BaseException:
        _close_snapshot_descriptors(directory, descriptor)
        raise
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_size <= 0
        or metadata.st_size > MAX_DATABASE_BYTES
    ):
        _close_snapshot_descriptors(directory, descriptor)
        raise unavailable("Persisted Code Map snapshot is unsafe")
    try:
        # The descriptor names the opened inode, preventing replacement from switching reads.
        connection = sqlite3.connect(
            f"file:/proc/self/fd/{descriptor}?mode=ro&immutable=1",
            uri=True,
            check_same_thread=False,
        )
        connection.execute("PRAGMA query_only = ON")
        connection.execute("PRAGMA trusted_schema = OFF")
        return directory, descriptor, connection, manifest_binding
    except sqlite3.Error as error:
        _close_snapshot_descriptors(directory, descriptor)
        raise unavailable("Persisted Code Map snapshot is unreadable", error)


def required_metadata(
    connection: sqlite3.Connection,
    workspace: LocalWorkspace,
    *,
    check: Callable[[], None] | None = None,
) -> SnapshotFingerprint:
    try:
        validate_canonical_schema(connection)
        values = dict(connection.execute("SELECT key, value FROM metadata"))
        if (
            values.get("schema_version") != SCHEMA_VERSION
            or values.get("index_version") != INDEX_VERSION
            or values.get("root") != str(workspace.root)
        ):
            raise ValueError("snapshot metadata is incompatible")
        corpus_hash = values.get("corpus_hash")
        worktree_fingerprint = values.get("worktree_fingerprint")
        if (
            not isinstance(corpus_hash, str)
            or len(corpus_hash) != 64
            or any(character not in "0123456789abcdef" for character in corpus_hash)
            or not isinstance(worktree_fingerprint, str)
            or len(worktree_fingerprint) != 64
            or any(character not in "0123456789abcdef" for character in worktree_fingerprint)
        ):
            raise ValueError("snapshot is incomplete")
        if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("snapshot integrity check failed")
        if not persisted_inventory_metadata_valid(connection, check=check):
            raise ValueError("snapshot inventory does not match its publication metadata")
    except (sqlite3.Error, ValueError) as error:
        raise unavailable("Persisted Code Map snapshot is invalid", error)
    return SnapshotFingerprint(
        workspace_id=workspace.workspace_id,
        corpus_hash=corpus_hash,
        index_version=values["index_version"],
    )
