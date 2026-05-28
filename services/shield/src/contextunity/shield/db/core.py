"""Module providing Module docstring is missing capabilities."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.shield.exceptions import ShieldValidationError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, load_pem_private_key

logger = get_contextunit_logger(__name__)


class ShieldDBCore:
    """Core sqlite and cryptography operations for Shield PKI."""

    def __init__(self, db_path: str, *, master_key: str = "") -> None:
        """Initialize a new instance of ShieldDBCore.

        Args:
            db_path (str): The db path parameter.
        """
        self._db_path = db_path
        self._fernet = None

        if master_key:
            from cryptography.fernet import Fernet

            self._fernet = Fernet(master_key.encode() if isinstance(master_key, str) else master_key)
            logger.info("ShieldDB: encryption enabled")
        else:
            logger.warning("ShieldDB: no SHIELD_MASTER_KEY \u2014 private keys stored UNENCRYPTED")

        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        """init schema."""
        conn = self._conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS project_keys (
                project_id TEXT PRIMARY KEY, kid TEXT NOT NULL, algorithm TEXT NOT NULL DEFAULT 'ed25519',
                public_key_b64 TEXT NOT NULL, private_key_encrypted BLOB NOT NULL,
                hmac_secret_encrypted TEXT, created_at REAL NOT NULL, rotated_at REAL NOT NULL,
                rotation_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS project_policies (
                project_id TEXT PRIMARY KEY, max_ttl_seconds INTEGER NOT NULL DEFAULT 86400,
                allowed_permissions TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS revoked_tokens (
                revocation_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, revoked_at REAL NOT NULL,
                reason TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_revoked_project ON revoked_tokens(project_id);
        """)
        existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(project_keys)").fetchall()}
        if "admin_token_hash" not in existing_cols:
            conn.execute("ALTER TABLE project_keys ADD COLUMN admin_token_hash TEXT")
        conn.commit()
        conn.close()

    def _conn(self) -> sqlite3.Connection:
        """conn.

        Returns:
            sqlite3.Connection: An instance of sqlite3.Connection.
        """
        return sqlite3.connect(self._db_path)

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
        if self._fernet:
            from cryptography.fernet import InvalidToken

            try:
                if encrypted.startswith("gAAAAA"):
                    return self._fernet.decrypt(encrypted.encode()).decode()
            except InvalidToken as exc:
                from contextunity.core.exceptions import ShieldDecryptionError

                raise ShieldDecryptionError(
                    "ShieldDB Decryption Failed: SHIELD_MASTER_KEY is invalid for this policy string."
                ) from exc
            except Exception:
                pass
        return encrypted
