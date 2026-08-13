# pyright: reportPrivateUsage=false
"""Canonical schema admission for the disposable Forge jobs repository."""

from __future__ import annotations

import fcntl
import os
import sqlite3
import stat

from .errors import ForgeJobStorageError
from .repository_contract import (
    _SCHEMA,
    _SCHEMA_VERSION,
    _validate_schema,
)
from .repository_storage import RepositoryStorageMixin


class RepositorySchemaMixin(RepositoryStorageMixin):
    """Create pristine state or fail closed unless canonical state is exact."""

    def _initialize(self) -> None:
        sidecars = (
            self.database,
            self.database.with_name(f"{self.database.name}-wal"),
            self.database.with_name(f"{self.database.name}-shm"),
        )
        for path in sidecars:
            if path.is_symlink():
                raise ForgeJobStorageError("Forge job storage must not use symlinks")
            if path.exists() and path.stat().st_uid != os.getuid():
                raise ForgeJobStorageError("Forge job storage has an unexpected owner")
            if path.exists() and stat.S_IMODE(path.stat().st_mode) != 0o600:
                raise ForgeJobStorageError("Forge job storage has insecure permissions")
        if not self.database.exists():
            try:
                descriptor = os.open(
                    self.database,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC,
                    0o600,
                )
            except FileExistsError:
                pass
            else:
                os.close(descriptor)
        if (
            self.database.is_symlink()
            or self.database.stat().st_uid != os.getuid()
            or stat.S_IMODE(self.database.stat().st_mode) != 0o600
        ):
            raise ForgeJobStorageError("Forge job storage failed secure creation")
        lock_descriptor = os.open(self.database, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
            connection = sqlite3.connect(self.database, timeout=10.0)
            try:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA foreign_keys=ON")
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                objects = {
                    (str(row[0]), str(row[1]))
                    for row in connection.execute(
                        "SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                }
                if not objects:
                    if version != 0:
                        raise ForgeJobStorageError("Unsupported Forge job schema version")
                    connection.executescript(_SCHEMA)
                else:
                    if version != _SCHEMA_VERSION:
                        raise ForgeJobStorageError("Unsupported Forge job schema version")
                if int(connection.execute("PRAGMA user_version").fetchone()[0]) != _SCHEMA_VERSION:
                    raise ForgeJobStorageError("Unsupported Forge job schema version")
                _validate_schema(connection)
                integrity = connection.execute("PRAGMA integrity_check(1)").fetchone()
                if integrity is None or str(integrity[0]).lower() != "ok":
                    raise ForgeJobStorageError("Forge job database integrity check failed")
                connection.commit()
            finally:
                connection.close()
        except sqlite3.DatabaseError as error:
            raise ForgeJobStorageError() from error
        finally:
            os.close(lock_descriptor)
        for path in sidecars:
            if path.exists():
                path.chmod(0o600)


__all__ = ["RepositorySchemaMixin"]
