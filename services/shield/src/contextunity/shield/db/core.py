"""Module providing Module docstring is missing capabilities."""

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
    """Core sqlite and cryptography operations for Shield PKI."""

    _db_path: str
    _fernet: Fernet | None

    def __init__(self, db_path: str, *, master_key: str = "", dev_mode: bool = False) -> None:
        """Initialize a new instance of ShieldDBCore.

        Args:
            db_path (str): The db path parameter.
            master_key (str): Fernet key for private-key encryption at rest.
            dev_mode (bool): Allow plaintext key storage for local development only.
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
        """init schema."""
        # NOTE: token revocation is enforced exclusively via the Redis-backed
        # RevocationStore (contextunity.shield.revocation), which is what
        # backend_resolver.is_token_revoked actually checks. There is
        # deliberately no local SQLite revocation table here — an earlier
        # version had one, but nothing in the enforcement path ever read it,
        # which made "revoke" silently a no-op. See the Token Revocation
        # Model plan for the full rationale.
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
        """Open a new sqlite connection for the Shield PKI database."""
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _conn(self) -> sqlite3.Connection:
        """conn.

        Returns:
            sqlite3.Connection: An instance of sqlite3.Connection.
        """
        return self.open_connection()

    def decrypt_private_blob(self, encrypted: bytes) -> bytes:
        """Decrypt a private-key blob using the configured Fernet key."""
        if self._fernet is None:
            return encrypted
        return self._fernet.decrypt(encrypted)

    def decrypt_hmac_secret_text(self, encrypted: str | None) -> str | None:
        """Decrypt an HMAC secret column value."""
        if not encrypted:
            return encrypted
        if self._fernet is None:
            return encrypted
        return self._fernet.decrypt(encrypted.encode()).decode()

    def fetch_project_key_blobs(self, project_id: str) -> tuple[bytes, str | None] | None:
        """Load encrypted private key and HMAC secret blobs for a project."""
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
        """encrypt key.

        Args:
            private_key (Ed25519PrivateKey): The private key parameter.

        Returns:
            bytes: An instance of bytes.
        """
        pem = private_key.private_bytes(
            encoding=Encoding.PEM, format=PrivateFormat.PKCS8, encryption_algorithm=NoEncryption()
        )
        return self._fernet.encrypt(pem) if self._fernet else pem

    def _decrypt_key(self, encrypted: bytes) -> Ed25519PrivateKey:
        """decrypt key.

        Args:
            encrypted (bytes): The encrypted parameter.

        Returns:
            Ed25519PrivateKey: An instance of Ed25519PrivateKey.

        Raises:
            ValueError: If parameter values are invalid.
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
        """encrypt secret.

        Args:
            secret (str): The secret parameter.

        Returns:
            str: The resulting string value.
        """
        return self._fernet.encrypt(secret.encode()).decode() if self._fernet else secret

    def _decrypt_secret(self, encrypted: str) -> str:
        """decrypt secret.

        Args:
            encrypted (str): The encrypted parameter.

        Returns:
            str: The resulting string value.

        Raises:
            ValueError: If parameter values are invalid.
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
        """encrypt string.

        Args:
            text (str): The text parameter.

        Returns:
            str: The resulting string value.
        """
        return self._fernet.encrypt(text.encode()).decode() if self._fernet else text

    def _decrypt_string(self, encrypted: str) -> str:
        """decrypt string.

        Args:
            encrypted (str): The encrypted parameter.

        Returns:
            str: The resulting string value.

        Raises:
            ValueError: If parameter values are invalid.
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
