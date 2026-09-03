# pyright: reportPrivateUsage=false
"""SQLite connection, event, and retention ownership."""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from .contracts import JobState
from .errors import ForgeJobStorageError
from .repository_contract import (
    MAX_EVENTS,
    MAX_TERMINAL_JOBS,
)
from .store_lock import (
    SIDECAR_LOCK_NAME,
    JobStoreLease,
    job_store_lock,
    validate_job_store_lease,
)

_FileIdentity = tuple[int, int]
_SidecarIdentities = tuple[_FileIdentity | None, _FileIdentity | None]
_MAX_MANIFEST_BYTES = 4096
_MANIFEST_NAME = "workspace-manifest.json"
_JOBS_DATABASE_NAME = "forge-jobs.sqlite3"


def _store_file_identity(
    path: Path, *, required: bool, allow_multiple_links: bool = False
) -> _FileIdentity | None:
    """Inspect one store file through a no-follow descriptor before SQLite sees it."""
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        if not required:
            return None
        raise ForgeJobStorageError("Forge job storage file is missing") from None
    except OSError as error:
        raise ForgeJobStorageError("Forge job storage file is unsafe") from error
    try:
        details = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if not stat.S_ISREG(details.st_mode):
        raise ForgeJobStorageError("Forge job storage file is not regular")
    if details.st_nlink != 1 and not allow_multiple_links:
        raise ForgeJobStorageError("Forge job storage file has multiple links")
    if details.st_uid != os.getuid():
        raise ForgeJobStorageError("Forge job storage has an unexpected owner")
    if stat.S_IMODE(details.st_mode) != 0o600:
        raise ForgeJobStorageError("Forge job storage has insecure permissions")
    return details.st_dev, details.st_ino


def _store_sidecars(database: Path) -> tuple[Path, Path]:
    return (
        database.with_name(f"{database.name}-wal"),
        database.with_name(f"{database.name}-shm"),
    )


def _open_store_lock(directory: Path) -> int:
    try:
        descriptor = os.open(
            directory,
            os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_DIRECTORY,
        )
    except OSError as error:
        raise ForgeJobStorageError("Forge job storage directory is unsafe") from error
    details = os.fstat(descriptor)
    if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid():
        os.close(descriptor)
        raise ForgeJobStorageError("Forge job storage directory is unsafe")
    return descriptor


def _validate_workspace_manifest(directory: int, *, workspace_id: str) -> None:
    """Validate a cache manifest through its already-bound directory descriptor."""
    descriptor = -1
    try:
        metadata = os.fstat(directory)
        if stat.S_IMODE(metadata.st_mode) != 0o700:
            raise ForgeJobStorageError("Forge job storage directory has insecure permissions")
        descriptor = os.open(
            _MANIFEST_NAME,
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory,
        )
        before = os.fstat(descriptor)
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_uid != os.getuid()
            or before.st_nlink != 1
            or stat.S_IMODE(before.st_mode) != 0o600
            or before.st_size > _MAX_MANIFEST_BYTES
        ):
            raise ForgeJobStorageError("Forge workspace manifest is unsafe")
        encoded = os.read(descriptor, _MAX_MANIFEST_BYTES + 1)
        after = os.fstat(descriptor)
        current = os.stat(_MANIFEST_NAME, dir_fd=directory, follow_symlinks=False)
        if (
            len(encoded) > _MAX_MANIFEST_BYTES
            or (before.st_dev, before.st_ino, before.st_size)
            != (after.st_dev, after.st_ino, after.st_size)
            or (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino)
        ):
            raise ForgeJobStorageError("Forge workspace manifest changed during read")
    except FileNotFoundError:
        return
    except OSError as error:
        raise ForgeJobStorageError("Forge workspace manifest is unsafe") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    try:
        payload = json.loads(encoded)
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ForgeJobStorageError("Forge workspace manifest is malformed") from error
    if not isinstance(payload, dict):
        raise ForgeJobStorageError("Forge workspace manifest does not match its cache directory")
    values = cast(dict[str, object], payload)
    if set(values) != {
        "common_dir",
        "common_dir_device",
        "common_dir_inode",
        "instance_token",
        "root",
        "version",
        "workspace_id",
    }:
        raise ForgeJobStorageError("Forge workspace manifest is malformed")
    if (
        values["workspace_id"] != workspace_id
        or not isinstance(values["version"], int)
        or isinstance(values["version"], bool)
        or not isinstance(values["root"], str)
        or not isinstance(values["common_dir"], str)
        or not isinstance(values["common_dir_device"], int)
        or isinstance(values["common_dir_device"], bool)
        or not isinstance(values["common_dir_inode"], int)
        or isinstance(values["common_dir_inode"], bool)
        or not isinstance(values["instance_token"], str)
        or not values["instance_token"]
    ):
        raise ForgeJobStorageError("Forge workspace manifest does not match its cache directory")


class RepositoryStorageMixin:
    _database_identity: _FileIdentity
    _open_store_lock = staticmethod(_open_store_lock)
    _store_file_identity = staticmethod(_store_file_identity)
    _store_sidecars = staticmethod(_store_sidecars)

    def __init__(
        self,
        database: Path,
        *,
        create: bool = True,
        workspace_id: str | None = None,
        expected_directory_identity: _FileIdentity | None = None,
        bound_directory_fd: int | None = None,
        store_lease: JobStoreLease | None = None,
    ) -> None:
        self.database = database
        self._database_directory = database.parent
        self._database_name = database.name
        self._create = create
        self._workspace_id = workspace_id or self._database_directory.name
        self._bound_directory_fd = bound_directory_fd
        self._store_lease = store_lease
        descriptor = self._open_store_directory()
        try:
            metadata = os.fstat(descriptor)
            self._directory_identity = metadata.st_dev, metadata.st_ino
            if (
                expected_directory_identity is not None
                and self._directory_identity != expected_directory_identity
            ):
                raise ForgeJobStorageError("Forge job storage directory was replaced")
            if self._database_name == _JOBS_DATABASE_NAME:
                _validate_workspace_manifest(descriptor, workspace_id=self._workspace_id)
        finally:
            os.close(descriptor)
        initialize = getattr(self, "_initialize", None)
        if not callable(initialize):
            raise TypeError("Forge job repository requires canonical schema admission")
        initialize()

    @contextmanager
    def _bound_store_directory(self) -> Generator[int]:
        descriptor = self._open_store_directory()
        try:
            metadata = os.fstat(descriptor)
            if (metadata.st_dev, metadata.st_ino) != self._directory_identity:
                raise ForgeJobStorageError("Forge job storage directory was replaced")
            if self._bound_directory_fd is None:
                try:
                    current = os.stat(self._database_directory, follow_symlinks=False)
                except OSError as error:
                    raise ForgeJobStorageError(
                        "Forge job storage directory was replaced"
                    ) from error
                if (current.st_dev, current.st_ino) != self._directory_identity:
                    raise ForgeJobStorageError("Forge job storage directory was replaced")
            if self._database_name == _JOBS_DATABASE_NAME:
                _validate_workspace_manifest(descriptor, workspace_id=self._workspace_id)
            yield descriptor
        finally:
            os.close(descriptor)

    def _open_store_directory(self) -> int:
        if self._bound_directory_fd is None:
            return self._open_store_lock(self._database_directory)
        descriptor = os.open(
            f"/proc/self/fd/{self._bound_directory_fd}/.",
            os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY,
        )
        metadata = os.fstat(descriptor)
        if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid():
            os.close(descriptor)
            raise ForgeJobStorageError("Forge job storage directory is unsafe")
        return descriptor

    def _database_path(self, directory: int) -> Path:
        return Path(f"/proc/self/fd/{directory}/{self._database_name}")

    def _validate_store_files(
        self, directory: int, *, expected_database: _FileIdentity | None = None
    ) -> _FileIdentity:
        database = self._database_path(directory)
        database_identity = self._store_file_identity(database, required=True)
        assert database_identity is not None
        if expected_database is not None and database_identity != expected_database:
            raise ForgeJobStorageError("Forge job storage database was replaced")
        self._sidecar_identities(directory)
        return database_identity

    def _sidecar_identities(self, directory: int) -> _SidecarIdentities:
        wal, shm = self._store_sidecars(self._database_path(directory))
        return (
            self._store_file_identity(wal, required=False),
            self._store_file_identity(shm, required=False, allow_multiple_links=True),
        )

    def _validate_sidecars(self, directory: int, expected: _SidecarIdentities) -> None:
        current = self._sidecar_identities(directory)
        if any(before is not None and after != before for before, after in zip(expected, current)):
            raise ForgeJobStorageError("Forge job storage sidecar was replaced")

    @contextmanager
    def _store_fence(self, directory: int, *, exclusive: bool) -> Generator[None]:
        if self._store_lease is not None:
            validate_job_store_lease(directory, self._store_lease, require_exclusive=exclusive)
            yield
            return
        with job_store_lock(self._database_directory, exclusive=exclusive, directory_fd=directory):
            yield

    @contextmanager
    def _sidecar_fence(self, directory: int) -> Generator[None]:
        """Serialize only SQLite connection open/close sidecar lifecycle transitions."""
        with job_store_lock(
            self._database_directory,
            exclusive=True,
            directory_fd=directory,
            lock_name=SIDECAR_LOCK_NAME,
        ):
            yield

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        with self._bound_store_directory() as lock_descriptor:
            if self._store_lease is None:
                fcntl.flock(lock_descriptor, fcntl.LOCK_SH)
            connection: sqlite3.Connection | None = None
            expected_database: _FileIdentity | None = None
            try:
                with self._sidecar_fence(lock_descriptor):
                    expected_database = self._validate_store_files(
                        lock_descriptor, expected_database=self._database_identity
                    )
                    expected_sidecars = self._sidecar_identities(lock_descriptor)
                    connection = sqlite3.connect(self._database_path(lock_descriptor), timeout=10.0)
                    opened_sidecars = self._sidecar_identities(lock_descriptor)
                    self._validate_store_files(lock_descriptor, expected_database=expected_database)
                    self._validate_sidecars(lock_descriptor, expected_sidecars)
                    connection.row_factory = sqlite3.Row
                    self._validate_store_files(lock_descriptor, expected_database=expected_database)
                    self._validate_sidecars(lock_descriptor, opened_sidecars)
                    connection.execute("PRAGMA foreign_keys=ON")
                assert connection is not None
                with self._store_fence(lock_descriptor, exclusive=False):
                    # SQLite owns WAL/SHM identities after a fenced bootstrap. The
                    # main database identity remains stable for the operation.
                    self._validate_store_files(lock_descriptor, expected_database=expected_database)
                    with connection:
                        yield connection
                    self._validate_store_files(lock_descriptor, expected_database=expected_database)
            finally:
                if connection is not None:
                    with self._sidecar_fence(lock_descriptor):
                        try:
                            self._validate_store_files(
                                lock_descriptor, expected_database=expected_database
                            )
                            self._sidecar_identities(lock_descriptor)
                        finally:
                            connection.close()

    @staticmethod
    def _next_admission_seq(connection: sqlite3.Connection, workspace_id: str) -> int:
        return int(
            connection.execute(
                "SELECT coalesce(max(admission_seq),0)+1 FROM forge_jobs WHERE workspace_id=?",
                (workspace_id,),
            ).fetchone()[0]
        )

    @staticmethod
    def _event(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        state: JobState,
        now: float,
        *,
        result_code: str | None = None,
        error_code: str | None = None,
    ) -> None:
        connection.execute(
            "INSERT INTO forge_job_events "
            "(job_id,workspace_id,kind,state,resource_key_hash,timestamp,result_code,error_code) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                row["job_id"],
                row["workspace_id"],
                row["kind"],
                state,
                row["resource_key_hash"],
                now,
                result_code,
                error_code,
            ),
        )

    def _prune(self, connection: sqlite3.Connection, now: float) -> None:
        connection.execute("DELETE FROM forge_job_subscriptions WHERE expires_at <= ?", (now,))
        cutoff = connection.execute(
            "SELECT event_seq FROM forge_job_events ORDER BY event_seq DESC LIMIT 1 OFFSET ?",
            (MAX_EVENTS - 1,),
        ).fetchone()
        if cutoff is not None:
            connection.execute(
                "DELETE FROM forge_job_subscriptions AS subscription "
                "WHERE subscription.expires_at>? AND EXISTS ("
                "SELECT 1 FROM forge_job_events AS event "
                "WHERE event.job_id=subscription.job_id "
                "AND event.event_seq>subscription.cursor AND event.event_seq<=?)",
                (now, int(cutoff["event_seq"])),
            )
        connection.execute(
            "DELETE FROM forge_jobs WHERE job_id IN ("
            "SELECT job_id FROM forge_jobs AS job WHERE state IN "
            "('succeeded','failed','superseded','canceled') "
            "AND NOT EXISTS (SELECT 1 FROM forge_job_subscriptions AS subscription "
            "WHERE subscription.job_id=job.job_id AND subscription.expires_at>?) "
            "ORDER BY updated_at DESC LIMIT -1 OFFSET ?)",
            (now, MAX_TERMINAL_JOBS),
        )
        connection.execute(
            "DELETE FROM forge_job_events AS event WHERE event.event_seq IN ("
            "SELECT event_seq FROM forge_job_events ORDER BY event_seq DESC LIMIT -1 OFFSET ?) "
            "AND NOT EXISTS (SELECT 1 FROM forge_job_subscriptions AS subscription "
            "WHERE subscription.job_id=event.job_id AND subscription.expires_at>? "
            "AND event.event_seq>subscription.cursor)",
            (MAX_EVENTS, now),
        )
