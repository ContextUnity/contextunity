# pyright: reportPrivateUsage=false
"""Canonical schema admission for the disposable Forge jobs repository."""

from __future__ import annotations

import fcntl
import os
import sqlite3

from .errors import ForgeJobStorageError
from .repository_contract import (
    _SCHEMA,
    _SCHEMA_VERSION,
    _validate_schema,
)
from .repository_storage import RepositoryStorageMixin


class RepositorySchemaMixin(RepositoryStorageMixin):
    """Admit current cache state or rebuild an incompatible disposable schema."""

    def _initialize(self) -> None:
        with self._bound_store_directory() as lock_descriptor:
            if self._store_lease is None:
                fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
            with self._store_fence(lock_descriptor, exclusive=True):
                database = self._database_path(lock_descriptor)
                database_identity = self._store_file_identity(database, required=False)
                wal, shm = self._store_sidecars(database)
                self._store_file_identity(wal, required=False)
                self._store_file_identity(shm, required=False, allow_multiple_links=True)
                if database_identity is None:
                    if not self._create:
                        raise ForgeJobStorageError("Forge job storage file is missing")
                    try:
                        descriptor = os.open(
                            self._database_name,
                            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
                            0o600,
                            dir_fd=lock_descriptor,
                        )
                    except FileExistsError:
                        pass
                    else:
                        os.close(descriptor)
                self._database_identity = self._validate_store_files(lock_descriptor)
                expected_sidecars = self._sidecar_identities(lock_descriptor)
                try:
                    connection = sqlite3.connect(database, timeout=10.0)
                    try:
                        self._validate_store_files(
                            lock_descriptor, expected_database=self._database_identity
                        )
                        self._validate_sidecars(lock_descriptor, expected_sidecars)
                        connection.row_factory = sqlite3.Row
                        connection.execute("PRAGMA foreign_keys=ON")
                        integrity = connection.execute("PRAGMA integrity_check(1)").fetchone()
                        if integrity is None or str(integrity[0]).lower() != "ok":
                            raise ForgeJobStorageError("Forge job database integrity check failed")
                        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                        objects = {
                            (str(row[0]), str(row[1]))
                            for row in connection.execute(
                                "SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
                            ).fetchall()
                        }
                        if not objects and version == 0:
                            if not self._create:
                                raise ForgeJobStorageError("Forge job cache schema is missing")
                            connection.executescript(_SCHEMA)
                        elif not self._schema_is_current(connection, version):
                            self._validate_store_files(
                                lock_descriptor, expected_database=self._database_identity
                            )
                            self._validate_sidecars(lock_descriptor, expected_sidecars)
                            connection.close()
                            self._recreate_cache(lock_descriptor)
                            connection = sqlite3.connect(database, timeout=10.0)
                            self._validate_store_files(
                                lock_descriptor, expected_database=self._database_identity
                            )
                            connection.row_factory = sqlite3.Row
                            connection.execute("PRAGMA foreign_keys=ON")
                            connection.executescript(_SCHEMA)
                        if (
                            int(connection.execute("PRAGMA user_version").fetchone()[0])
                            != _SCHEMA_VERSION
                        ):
                            raise ForgeJobStorageError("Unsupported Forge job schema version")
                        _validate_schema(connection)
                        connection.commit()
                        connection.execute("PRAGMA journal_mode=WAL")
                        connection.execute("PRAGMA synchronous=FULL")
                    finally:
                        connection.close()
                except sqlite3.DatabaseError as error:
                    raise ForgeJobStorageError() from error
                self._validate_store_files(
                    lock_descriptor, expected_database=self._database_identity
                )

    def _schema_is_current(self, connection: sqlite3.Connection, version: int) -> bool:
        try:
            if version != _SCHEMA_VERSION:
                raise ForgeJobStorageError("Unsupported Forge job schema version")
            _validate_schema(connection)
        except ForgeJobStorageError:
            if not self._create:
                raise
            return False
        return True

    def _recreate_cache(self, directory: int) -> None:
        """Replace only safe cache files while holding the exclusive store fence."""
        self._validate_store_files(directory, expected_database=self._database_identity)
        database = self._database_path(directory)
        targets = (*self._store_sidecars(database), database)
        identities = [
            self._store_file_identity(path, required=path == database) for path in targets
        ]
        for path, identity in zip(targets, identities):
            if identity is not None:
                if self._store_file_identity(path, required=True) != identity:
                    raise ForgeJobStorageError("Forge job storage file was replaced")
                os.unlink(path.name, dir_fd=directory)
        descriptor = os.open(
            self._database_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory,
        )
        os.close(descriptor)
        os.fsync(directory)
        self._database_identity = self._validate_store_files(directory)


__all__ = ["RepositorySchemaMixin"]
