"""SqliteSecretStore — persistent, Fernet-encrypted secret backend.

Reuses Shield's existing SQLite database (the same file as the PKI store). Values are
encrypted with the secret-store key derived from ``SHIELD_MASTER_KEY``. Encryption is
mandatory outside dev mode (fail-closed); plaintext is permitted only when
``dev_mode=True``.

This is the MVP backend from the Secrets Vault plan — it closes the gap where the
only working backend was ``EnvSecretStore`` (in-memory, plaintext, lost on restart).
It carries no new dependency (no ``asyncpg``); Postgres remains a future step for
the multi-instance case.

Each operation runs as one synchronous unit (connection, SQL, Fernet) on a worker
thread, so a contended SQLite lock never blocks Shield's event loop.

Secret values are encrypted at rest and are NEVER logged.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.introspection import narrow_string_dict
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.shield.db.sqlite_access import SqlRow, fetch_all, fetch_one, sql_int, sql_text
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.key_derivation import KeyPurpose, derive_purpose_fernet, validate_key_version
from contextunity.shield.secrets.models import SecretMeta, SecretValue
from cryptography.fernet import Fernet, InvalidToken

logger = get_contextunit_logger(__name__)

# How long a connection waits for another writer's lock before SQLite fails the call.
_BUSY_TIMEOUT_SECONDS = 5.0


def _build_fernet(master_key: str, *, dev_mode: bool, key_version: int) -> Fernet | None:
    """Build the secret-store cipher, mirroring ShieldDBCore policy."""
    if master_key:
        return derive_purpose_fernet(master_key, KeyPurpose.SECRET_STORE, key_version=key_version)
    if not dev_mode:
        raise ConfigurationError(
            "SHIELD_MASTER_KEY is required outside dev mode: SqliteSecretStore refuses "
            "to store secrets unencrypted. Set SHIELD_MASTER_KEY or use DEV_MODE=1 for "
            "local development."
        )
    validate_key_version(KeyPurpose.SECRET_STORE, key_version)
    logger.warning("SqliteSecretStore: no SHIELD_MASTER_KEY — secrets stored UNENCRYPTED (dev mode)")
    return None


_COLS = (
    "path, version, tenant_id, value_encrypted, encryption_backend, "
    "created_by, tags, created_at, updated_at, expires_at"
)


def _to_dt(ts: object) -> datetime:
    return (
        datetime.fromtimestamp(float(ts), tz=timezone.utc)
        if isinstance(ts, (int, float))
        else datetime.now(timezone.utc)
    )


def _opt_dt(ts: object) -> datetime | None:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc) if isinstance(ts, (int, float)) else None


def _is_expired(row: SqlRow) -> bool:
    expires_at = _opt_dt(row.get("expires_at"))
    return expires_at is not None and expires_at < datetime.now(timezone.utc)


class SqliteSecretStore:
    """SQLite-backed secret store with Fernet encryption at rest.

    - Persists secrets across process restarts.
    - Encrypted at rest with the secret-store purpose key (fail-closed outside dev mode).
    - Per-(path, tenant) monotonic versioning; soft-delete only.
    """

    def __init__(self, db_path: str, *, master_key: str = "", dev_mode: bool = False, key_version: int = 1) -> None:
        """Initialize the store and ensure its schema exists.

        Args:
            db_path: Path to the SQLite database (shared with the PKI store).
            master_key: Root key; values are encrypted with its secret-store key.
            dev_mode: Allow plaintext storage for local dev only.
            key_version: Secret-store key version of the stored values.
        """
        self._db_path = db_path
        self._fernet = _build_fernet(master_key, dev_mode=dev_mode, key_version=key_version)
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        logger.info("SqliteSecretStore initialized (encrypted=%s, db=%s)", self._fernet is not None, db_path)

    # ── connection / schema ───────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=_BUSY_TIMEOUT_SECONDS)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _write_transaction(self) -> Generator[sqlite3.Connection]:
        """Hold the SQLite write lock for the block: commit on success, roll back on error, always close."""
        with closing(self._connect()) as conn, conn:
            _ = conn.execute("BEGIN IMMEDIATE")
            yield conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            _ = conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS secrets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    tenant_id TEXT NOT NULL DEFAULT '',
                    value_encrypted TEXT NOT NULL,
                    encryption_backend TEXT NOT NULL DEFAULT 'fernet',
                    created_by TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL,
                    deleted_at REAL,
                    UNIQUE (path, version, tenant_id)
                );
                CREATE INDEX IF NOT EXISTS idx_secrets_path_tenant ON secrets(path, tenant_id);
                """
            )
            conn.commit()
        finally:
            conn.close()

    # ── encryption ────────────────────────────────────────────────────

    def _encrypt(self, value: str) -> tuple[str, str]:
        """Return (stored_value, encryption_backend)."""
        if self._fernet is None:
            return value, "none"
        return self._fernet.encrypt(value.encode()).decode(), "fernet"

    def _decrypt(self, stored: str, backend: str) -> str:
        if backend != "fernet":
            return stored
        if self._fernet is None:
            raise ConfigurationError("Secret is Fernet-encrypted but no SHIELD_MASTER_KEY is configured to decrypt it.")
        try:
            return self._fernet.decrypt(stored.encode()).decode()
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            from contextunity.core.exceptions import ShieldDecryptionError

            raise ShieldDecryptionError(
                "SqliteSecretStore: decryption failed — the master key or secret-store key version does not match, "
                "or the value predates purpose keys (run 'contextshield migrate-legacy-keys')."
            ) from exc

    def _meta_from_row(self, row: SqlRow) -> SecretMeta:
        tags_raw = row.get("tags")
        try:
            tags = narrow_string_dict(json_loads(tags_raw)) if isinstance(tags_raw, str) and tags_raw else {}
        except ValueError as exc:
            raise ShieldValidationError(f"Stored tags of secret '{sql_text(row, 'path')}' are not valid JSON") from exc
        return SecretMeta(
            path=sql_text(row, "path"),
            version=sql_int(row, "version"),
            tenant_id=sql_text(row, "tenant_id"),
            encryption_backend=sql_text(row, "encryption_backend"),
            created_by=sql_text(row, "created_by"),
            tags=tags,
            created_at=_to_dt(row.get("created_at")),
            updated_at=_to_dt(row.get("updated_at")),
            expires_at=_opt_dt(row.get("expires_at")),
        )

    # ── synchronous operations (worker thread only) ───────────────────

    def _get_sync(self, path: str, *, version: int, tenant_id: str) -> SecretValue | None:
        with closing(self._connect()) as conn:
            if version > 0:
                row = fetch_one(
                    conn,
                    f"SELECT {_COLS} FROM secrets "
                    "WHERE path = ? AND tenant_id = ? AND version = ? AND deleted_at IS NULL",
                    (path, tenant_id, version),
                )
            else:
                row = self._latest_row(conn, path, tenant_id)

        if row is None:
            return None
        if _is_expired(row):
            logger.warning("Secret '%s' expired", path)
            return None

        value = self._decrypt(
            sql_text(row, "value_encrypted"),
            sql_text(row, "encryption_backend"),
        )
        return SecretValue(**self._meta_from_row(row).model_dump(), value=value)

    def _latest_row(self, conn: sqlite3.Connection, path: str, tenant_id: str) -> SqlRow | None:
        """Return the highest non-deleted version's row, expired or not."""
        return fetch_one(
            conn,
            f"SELECT {_COLS} FROM secrets "
            "WHERE path = ? AND tenant_id = ? AND deleted_at IS NULL "
            "ORDER BY version DESC LIMIT 1",
            (path, tenant_id),
        )

    def _write_version_sync(
        self,
        path: str,
        value: str,
        *,
        tenant_id: str,
        created_by: str,
        tags: dict[str, str],
        ttl_seconds: int = 0,
        invalidate_previous: bool = False,
    ) -> tuple[int, SecretMeta]:
        """Insert the next version and optionally soft-delete earlier ones in one transaction.

        Returns the live version it supersedes (0 without one) and the new version's metadata.
        """
        if not path or not value:
            raise ShieldValidationError("SqliteSecretStore requires non-empty path and value")
        stored_value, backend = self._encrypt(value)
        with self._write_transaction() as conn:
            now = time.time()
            expires_at = now + ttl_seconds if ttl_seconds > 0 else None
            current = self._latest_row(conn, path, tenant_id)
            old_version = sql_int(current, "version") if current is not None and not _is_expired(current) else 0
            # Deleted rows count too: (path, version, tenant_id) stays unique across soft-deletes.
            max_row = fetch_one(
                conn,
                "SELECT COALESCE(MAX(version), 0) AS max_version FROM secrets WHERE path = ? AND tenant_id = ?",
                (path, tenant_id),
            )
            meta = SecretMeta(
                path=path,
                version=(sql_int(max_row, "max_version") if max_row is not None else 0) + 1,
                tenant_id=tenant_id,
                created_by=created_by,
                tags=tags,
                encryption_backend=backend,
                created_at=_to_dt(now),
                updated_at=_to_dt(now),
                expires_at=_opt_dt(expires_at),
            )
            _ = conn.execute(
                "INSERT INTO secrets (path, version, tenant_id, value_encrypted, encryption_backend, "
                "created_by, tags, created_at, updated_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    path,
                    meta.version,
                    tenant_id,
                    stored_value,
                    backend,
                    created_by,
                    json_dumps(tags),
                    now,
                    now,
                    expires_at,
                ),
            )
            # Not tied to old_version: live versions can sit behind an expired latest one.
            if invalidate_previous:
                _ = conn.execute(
                    "UPDATE secrets SET deleted_at = ? "
                    "WHERE path = ? AND tenant_id = ? AND version < ? AND deleted_at IS NULL",
                    (now, path, tenant_id, meta.version),
                )
        return old_version, meta

    def _list_sync(self, prefix: str, *, tenant_id: str) -> list[SecretMeta]:
        with closing(self._connect()) as conn:
            rows = fetch_all(
                conn,
                f"SELECT {_COLS} FROM secrets WHERE tenant_id = ? AND deleted_at IS NULL "
                "ORDER BY path ASC, version DESC",
                (tenant_id,),
            )

        seen: set[str] = set()
        results: list[SecretMeta] = []
        for row in rows:
            path = sql_text(row, "path")
            if path in seen:  # rows are version-desc, so the first per path is latest
                continue
            seen.add(path)
            if path.startswith(prefix) and not _is_expired(row):
                results.append(self._meta_from_row(row))
        return results

    def _delete_sync(self, path: str, *, version: int, tenant_id: str) -> bool:
        sql = "UPDATE secrets SET deleted_at = ? WHERE path = ? AND tenant_id = ? AND deleted_at IS NULL"
        params: tuple[object, ...] = (time.time(), path, tenant_id)
        if version > 0:
            sql, params = f"{sql} AND version = ?", (*params, version)
        with self._write_transaction() as conn:
            return conn.execute(sql, params).rowcount > 0

    # ── SecretBackend Protocol ────────────────────────────────────────

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        """Get the latest (or a specific) non-deleted secret version."""
        return await asyncio.to_thread(self._get_sync, path, version=version, tenant_id=tenant_id)

    async def put(
        self,
        path: str,
        value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        tags: dict[str, str] | None = None,
        ttl_seconds: int = 0,
    ) -> SecretMeta:
        """Store a new version of a secret. Returns metadata for the new version."""
        _, meta = await asyncio.to_thread(
            self._write_version_sync,
            path,
            value,
            tenant_id=tenant_id,
            created_by=created_by,
            tags=tags or {},
            ttl_seconds=ttl_seconds,
        )
        logger.info("Stored secret '%s' v%d (tenant=%s, by=%s)", path, meta.version, tenant_id, created_by)
        return meta

    async def list(self, prefix: str = "", *, tenant_id: str = "") -> list[SecretMeta]:
        """List latest non-deleted secret versions (metadata only, no values)."""
        return await asyncio.to_thread(self._list_sync, prefix, tenant_id=tenant_id)

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        """Write a new version and optionally soft-delete the earlier ones in one transaction.

        Returns (old_version, new_version); old_version is 0 without a live current version.
        """
        old_version, meta = await asyncio.to_thread(
            self._write_version_sync,
            path,
            new_value,
            tenant_id=tenant_id,
            created_by=created_by,
            tags={},
            invalidate_previous=invalidate_previous,
        )
        logger.info("Rotated secret '%s' to v%d (tenant=%s, by=%s)", path, meta.version, tenant_id, created_by)
        return old_version, meta.version

    async def delete(self, path: str, *, version: int = 0, tenant_id: str = "") -> bool:
        """Soft-delete a secret (a specific version, or all versions when version=0)."""
        deleted = await asyncio.to_thread(self._delete_sync, path, version=version, tenant_id=tenant_id)
        if deleted:
            logger.info("Soft-deleted secret '%s' (tenant=%s, version=%s)", path, tenant_id, version or "all")
        return deleted


__all__ = ["SqliteSecretStore"]
