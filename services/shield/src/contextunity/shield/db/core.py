"""SQLite connection, schema, and encryption helpers for Shield PKI storage."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.db.sqlite_access import fetch_one, sql_bytes, sql_optional_text, sql_text
from contextunity.shield.exceptions import ShieldValidationError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, load_pem_private_key

logger = get_contextunit_logger(__name__)


class ShieldDBCore:
    """Own SQLite setup and encryption at rest for Shield project records."""

    _db_path: str
    _fernet: Fernet | None

    def __init__(self, db_path: str, *, master_key: str = "", dev_mode: bool = False) -> None:
        """Open Shield PKI storage with a master key or explicit development mode.

        Args:
            db_path: SQLite database path; parent directories are created.
            master_key: Fernet key for private-key encryption at rest.
            dev_mode: Permit plaintext storage only when no master key is set.

        Raises:
            ShieldValidationError: If ``master_key`` is not a valid Fernet key.
            ConfigurationError: If no master key is set outside development mode.
        """
        self._db_path = db_path
        self._fernet = None

        if master_key:
            try:
                self._fernet = Fernet(master_key.encode())
            except (ValueError, TypeError) as exc:
                raise ShieldValidationError(
                    f"SHIELD_MASTER_KEY is not a valid Fernet key (urlsafe base64, 32 bytes): {exc}"
                ) from exc
            logger.info("ShieldDB: encryption enabled")
        else:
            if not dev_mode:
                raise ConfigurationError(
                    "SHIELD_MASTER_KEY is required outside dev mode: ShieldDB refuses "
                    "to store private keys unencrypted. Set SHIELD_MASTER_KEY or use "
                    "DEV_MODE=1 for local development."
                )
            logger.warning("ShieldDB: no SHIELD_MASTER_KEY \u2014 private keys stored UNENCRYPTED")

        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        """Create project tables and add required columns to existing tables."""
        # Token revocation is checked through Redis RevocationStore, not SQLite.
        conn = self._conn()
        _ = conn.executescript("""
            CREATE TABLE IF NOT EXISTS project_keys (
                project_id TEXT PRIMARY KEY, kid TEXT NOT NULL, algorithm TEXT NOT NULL DEFAULT 'ed25519',
                public_key_b64 TEXT NOT NULL, private_key_encrypted BLOB NOT NULL,
                hmac_secret_encrypted TEXT, created_at REAL NOT NULL, rotated_at REAL NOT NULL,
                rotation_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS project_policies (
                project_id TEXT PRIMARY KEY, max_ttl_seconds INTEGER NOT NULL DEFAULT 3600,
                allowed_permissions TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
        """)
        from .sqlite_access import fetch_all

        existing_cols: set[str] = set()
        for pragma_row in fetch_all(conn, "PRAGMA table_info(project_keys)"):
            existing_cols.add(sql_text(pragma_row, "name"))
        if "admin_token_hash" not in existing_cols:
            _ = conn.execute("ALTER TABLE project_keys ADD COLUMN admin_token_hash TEXT")

        policy_cols: set[str] = set()
        for pragma_row in fetch_all(conn, "PRAGMA table_info(project_policies)"):
            policy_cols.add(sql_text(pragma_row, "name"))
        if "allowed_tenants" not in policy_cols:
            # Admin-provisioned tenant grant scope (v1alpha7 Phase E1). Default
            # '[]' means "no extra tenants granted" — issue_session_token still
            # clamps to {project_id} unconditionally, so existing single-tenant
            # projects are unaffected by this column appearing empty.
            _ = conn.execute("ALTER TABLE project_policies ADD COLUMN allowed_tenants TEXT NOT NULL DEFAULT '[]'")
        conn.commit()
        conn.close()

    def open_connection(self) -> sqlite3.Connection:
        """Open a new SQLite connection with named-column rows.

        Returns:
            Connection to the Shield PKI database; callers close it.
        """
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _conn(self) -> sqlite3.Connection:
        """Return a new Shield PKI database connection.

        Returns:
            SQLite connection with named-column rows.
        """
        return self.open_connection()

    def decrypt_private_blob(self, encrypted: bytes) -> bytes:
        """Decrypt a private-key blob, or return it unchanged in development mode.

        Args:
            encrypted: Stored private-key bytes.

        Returns:
            Plaintext PEM bytes.
        """
        if self._fernet is None:
            return encrypted
        return self._fernet.decrypt(encrypted)

    def decrypt_hmac_secret_text(self, encrypted: str | None) -> str | None:
        """Decrypt a stored HMAC secret when encryption is configured.

        Args:
            encrypted: Stored ciphertext, plaintext in development mode, or
                ``None`` when no HMAC secret exists.

        Returns:
            Plaintext secret or ``None`` when absent.
        """
        if not encrypted:
            return encrypted
        if self._fernet is None:
            return encrypted
        return self._fernet.decrypt(encrypted.encode()).decode()

    def fetch_project_key_blobs(self, project_id: str) -> tuple[bytes, str | None] | None:
        """Fetch raw stored key blobs for a project.

        Args:
            project_id: Project whose key record is read.

        Returns:
            Private-key bytes and optional HMAC secret text as stored, or
            ``None`` when the project does not exist.
        """
        conn = self._conn()
        try:
            row = fetch_one(
                conn,
                "SELECT private_key_encrypted, hmac_secret_encrypted FROM project_keys WHERE project_id = ?",
                (project_id,),
            )
            if row is None:
                return None
            return sql_bytes(row, "private_key_encrypted"), sql_optional_text(row, "hmac_secret_encrypted")
        finally:
            conn.close()

    def _encrypt_key(self, private_key: Ed25519PrivateKey) -> bytes:
        """Serialize an Ed25519 key and encrypt it when Fernet is configured.

        Args:
            private_key: Key to serialize as PKCS8 PEM.

        Returns:
            Fernet ciphertext, or plaintext PEM in development mode.
        """
        pem = private_key.private_bytes(
            encoding=Encoding.PEM, format=PrivateFormat.PKCS8, encryption_algorithm=NoEncryption()
        )
        return self._fernet.encrypt(pem) if self._fernet else pem

    def _decrypt_key(self, encrypted: bytes) -> Ed25519PrivateKey:
        """Load an Ed25519 private key from stored bytes.

        Args:
            encrypted: Fernet ciphertext or development-mode PEM bytes.

        Returns:
            Parsed signing key.

        Raises:
            ShieldDecryptionError: If the configured master key cannot decrypt
                the stored ciphertext.
            ShieldValidationError: If the decoded key is not Ed25519.
        """
        if self._fernet:
            from cryptography.fernet import InvalidToken

            try:
                pem = self._fernet.decrypt(encrypted)
            except InvalidToken as exc:
                from contextunity.core.exceptions import ShieldDecryptionError

                raise ShieldDecryptionError(
                    "ShieldDB Decryption Failed: SHIELD_MASTER_KEY is invalid or the project key was encrypted with a different master key."
                ) from exc
        else:
            pem = encrypted

        key = load_pem_private_key(pem, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ShieldValidationError("Stored key is not Ed25519")
        return key

    def _encrypt_secret(self, secret: str) -> str:
        """Encrypt a secret when Fernet is configured.

        Args:
            secret: Plaintext secret.

        Returns:
            Fernet ciphertext, or unchanged plaintext in development mode.
        """
        return self._fernet.encrypt(secret.encode()).decode() if self._fernet else secret

    def _decrypt_secret(self, encrypted: str) -> str:
        """Decrypt a stored secret using the configured master key.

        Args:
            encrypted: Fernet ciphertext or development-mode plaintext.

        Returns:
            Plaintext secret.

        Raises:
            ShieldDecryptionError: If the configured master key cannot decrypt
                the stored ciphertext.
        """
        if self._fernet:
            from cryptography.fernet import InvalidToken

            try:
                return self._fernet.decrypt(encrypted.encode()).decode()
            except InvalidToken as exc:
                from contextunity.core.exceptions import ShieldDecryptionError

                raise ShieldDecryptionError(
                    "ShieldDB Decryption Failed: SHIELD_MASTER_KEY is invalid or secret was encrypted with a different master key."
                ) from exc
        return encrypted

    def _encrypt_string(self, text: str) -> str:
        """Encrypt policy text when Fernet is configured.

        Args:
            text: Plaintext policy value.

        Returns:
            Fernet ciphertext, or unchanged text in development mode.
        """
        return self._fernet.encrypt(text.encode()).decode() if self._fernet else text

    def _decrypt_string(self, encrypted: str) -> str:
        """Decrypt Fernet-tagged policy text and preserve plaintext values.

        Args:
            encrypted: Stored policy value, possibly Fernet ciphertext.

        Returns:
            Plaintext policy value; empty and untagged values are unchanged.

        Raises:
            ShieldDecryptionError: If Fernet-tagged text cannot be decrypted.
        """
        if not encrypted:
            return encrypted
        # Policy columns may hold legacy plaintext alongside Fernet ciphertext.
        # Only values carrying the Fernet magic prefix ("gAAAAA") are ciphertext;
        # anything else is returned verbatim. Once a value IS identified as
        # ciphertext, a decryption failure means a wrong/rotated master key or
        # corruption — it must surface, never be silently returned as if it were
        # plaintext (that would mask tampering and leak ciphertext downstream).
        if not self._fernet or not encrypted.startswith("gAAAAA"):
            return encrypted

        from cryptography.fernet import InvalidToken

        try:
            return self._fernet.decrypt(encrypted.encode()).decode()
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            from contextunity.core.exceptions import ShieldDecryptionError

            raise ShieldDecryptionError(
                "ShieldDB Decryption Failed: SHIELD_MASTER_KEY is invalid for this policy string."
            ) from exc
