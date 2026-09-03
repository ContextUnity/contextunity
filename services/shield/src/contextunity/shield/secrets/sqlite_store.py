"""SqliteSecretStore — persistent, Fernet-encrypted secret backend.

Reuses Shield's existing SQLite database (the same file as the PKI store) and the
same ``SHIELD_MASTER_KEY`` Fernet policy: encryption is mandatory outside dev mode
(fail-closed), plaintext is permitted only when ``dev_mode=True``.

This is the MVP backend from the Secrets Vault plan — it closes the gap where the
only working backend was ``EnvSecretStore`` (in-memory, plaintext, lost on restart).
It carries no new dependency (no ``asyncpg``); Postgres remains a future step for
the multi-instance case.

Secret values are encrypted at rest and are NEVER logged.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_json_dict
from contextunity.shield.db.sqlite_access import SqlRow, fetch_all, fetch_one, sql_int, sql_text
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.secrets.models import SecretMeta, SecretValue
from cryptography.fernet import Fernet, InvalidToken

logger = get_contextunit_logger(__name__)


def _build_fernet(master_key: str, *, dev_mode: bool) -> Fernet | None:
    """Build the Fernet used for secret encryption, mirroring ShieldDBCore policy."""
    if master_key:
        try:
            return Fernet(master_key.encode())
        except (ValueError, TypeError) as exc:
            raise ShieldValidationError(
                f"SHIELD_MASTER_KEY is not a valid Fernet key (urlsafe base64, 32 bytes): {exc}"
            ) from exc
    if not dev_mode:
        raise ConfigurationError(
            "SHIELD_MASTER_KEY is required outside dev mode: SqliteSecretStore refuses "
            "to store secrets unencrypted. Set SHIELD_MASTER_KEY or use DEV_MODE=1 for "
            "local development."
        )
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


def _str_dict(value: object) -> dict[str, str]:
    """Narrow a parsed-JSON value to ``dict[str, str]``, dropping non-string entries."""
    if not is_json_dict(value):
        return {}
    result: dict[str, str] = {}
    for key, val in value.items():
        if isinstance(val, str):
            result[key] = val
    return result


class SqliteSecretStore:
    """SQLite-backed secret store with Fernet encryption at rest.

    - Persistent (survives restart), unlike ``EnvSecretStore``.
    - Encrypted at rest with ``SHIELD_MASTER_KEY`` (fail-closed outside dev mode).
    - Per-(path, tenant) monotonic versioning; soft-delete only.
    """

    def __init__(self, db_path: str, *, master_key: str = "", dev_mode: bool = False) -> None:
        """Initialize the store and ensure its schema exists.

        Args:
            db_path: Path to the SQLite database (shared with the PKI store).
            master_key: Fernet key for encrypting secret values at rest.
            dev_mode: Allow plaintext storage for local dev only.
        """
        self._db_path = db_path
        self._fernet = _build_fernet(master_key, dev_mode=dev_mode)
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        logger.info("SqliteSecretStore initialized (encrypted=%s, db=%s)", self._fernet is not None, db_path)

    # ── connection / schema ───────────────────────────────────────────

    def _connect(self):
        import sqlite3

        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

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
                "SqliteSecretStore: decryption failed — SHIELD_MASTER_KEY is invalid or was rotated."
            ) from exc

    def _meta_from_row(self, row: SqlRow) -> SecretMeta:
        tags_raw = row.get("tags")
        tags = _str_dict(json.loads(tags_raw)) if isinstance(tags_raw, str) and tags_raw else {}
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

    # ── SecretBackend Protocol ────────────────────────────────────────

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        """Get the latest (or a specific) non-deleted secret version."""
        conn = self._connect()
        try:
            if version > 0:
                row = fetch_one(
                    conn,
                    f"SELECT {_COLS} FROM secrets "
                    "WHERE path = ? AND tenant_id = ? AND version = ? AND deleted_at IS NULL",
                    (path, tenant_id, version),
                )
            else:
                row = fetch_one(
                    conn,
                    f"SELECT {_COLS} FROM secrets "
                    "WHERE path = ? AND tenant_id = ? AND deleted_at IS NULL "
                    "ORDER BY version DESC LIMIT 1",
                    (path, tenant_id),
                )
        finally:
            conn.close()

        if row is None:
            return None

        expires_at = _opt_dt(row.get("expires_at"))
        if expires_at is not None and expires_at < datetime.now(timezone.utc):
            logger.warning("Secret '%s' expired", path)
            return None

        meta = self._meta_from_row(row)
        value = self._decrypt(
            sql_text(row, "value_encrypted"),
            sql_text(row, "encryption_backend"),
        )
        return SecretValue(**meta.model_dump(), value=value)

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
        if not path or not value:
            raise ShieldValidationError("SqliteSecretStore.put requires non-empty path and value")

        now = time.time()
        expires_at = (now + ttl_seconds) if ttl_seconds > 0 else None
        stored_value, backend = self._encrypt(value)
        tags_json = json.dumps(tags or {})

        conn = self._connect()
        try:
            max_row = fetch_one(
                conn,
                "SELECT MAX(version) AS max_version FROM secrets WHERE path = ? AND tenant_id = ?",
                (path, tenant_id),
            )
            max_value = max_row.get("max_version") if max_row is not None else None
            current_max = max_value if isinstance(max_value, int) else 0
            new_version = current_max + 1

            _ = conn.execute(
                "INSERT INTO secrets (path, version, tenant_id, value_encrypted, encryption_backend, "
                "created_by, tags, created_at, updated_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (path, new_version, tenant_id, stored_value, backend, created_by, tags_json, now, now, expires_at),
            )
            conn.commit()
        finally:
            conn.close()

        logger.info("Stored secret '%s' v%d (tenant=%s, by=%s)", path, new_version, tenant_id, created_by)
        return SecretMeta(
            path=path,
            version=new_version,
            tenant_id=tenant_id,
            created_by=created_by,
            tags=tags or {},
            encryption_backend=backend,
            created_at=_to_dt(now),
            updated_at=_to_dt(now),
            expires_at=_opt_dt(expires_at),
        )

    async def list(self, prefix: str = "", *, tenant_id: str = "") -> list[SecretMeta]:
        """List latest non-deleted secret versions (metadata only, no values)."""
        conn = self._connect()
        try:
            rows = fetch_all(
                conn,
                f"SELECT {_COLS} FROM secrets WHERE tenant_id = ? AND deleted_at IS NULL "
                "ORDER BY path ASC, version DESC",
                (tenant_id,),
            )
        finally:
            conn.close()

        seen: set[str] = set()
        results: list[SecretMeta] = []
        now = datetime.now(timezone.utc)
        for row in rows:
            path = sql_text(row, "path")
            if path in seen:  # rows are version-desc, so the first per path is latest
                continue
            seen.add(path)
            expires_at = _opt_dt(row.get("expires_at"))
            if expires_at is not None and expires_at < now:
                continue
            if prefix and not path.startswith(prefix):
                continue
            results.append(self._meta_from_row(row))
        return results

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        """Rotate a secret: write a new version. Returns (old_version, new_version)."""
        current = await self.get(path, tenant_id=tenant_id)
        old_version = current.version if current else 0

        meta = await self.put(path, new_value, tenant_id=tenant_id, created_by=created_by)

        if invalidate_previous and old_version > 0:
            now = time.time()
            conn = self._connect()
            try:
                _ = conn.execute(
                    "UPDATE secrets SET deleted_at = ? "
                    "WHERE path = ? AND tenant_id = ? AND version < ? AND deleted_at IS NULL",
                    (now, path, tenant_id, meta.version),
                )
                conn.commit()
            finally:
                conn.close()

        return old_version, meta.version

    async def delete(self, path: str, *, version: int = 0, tenant_id: str = "") -> bool:
        """Soft-delete a secret (a specific version, or all versions when version=0)."""
        now = time.time()
        conn = self._connect()
        try:
            if version > 0:
                cursor = conn.execute(
                    "UPDATE secrets SET deleted_at = ? "
                    "WHERE path = ? AND tenant_id = ? AND version = ? AND deleted_at IS NULL",
                    (now, path, tenant_id, version),
                )
            else:
                cursor = conn.execute(
                    "UPDATE secrets SET deleted_at = ? WHERE path = ? AND tenant_id = ? AND deleted_at IS NULL",
                    (now, path, tenant_id),
                )
            conn.commit()
            deleted = getattr(cursor, "rowcount", 0) > 0
        finally:
            conn.close()

        if deleted:
            logger.info("Soft-deleted secret '%s' (tenant=%s, version=%s)", path, tenant_id, version or "all")
        return deleted


__all__ = ["SqliteSecretStore"]
