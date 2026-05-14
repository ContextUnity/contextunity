"""MappingStore — encrypted storage for PII ↔ token mappings.

Provides consistent masking within a session: same real value always
maps to the same token. Different sessions are isolated.

"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError

from contextunity.router.cortex.privacy.masking.contracts import (
    MaskingAuditMetadata,
    MaskingEntityCounts,
    MaskingOperation,
)
from contextunity.router.cortex.privacy.masking.encryption import (
    EncryptionBackend,
    EphemeralAES256Backend,
    PlaintextBackend,
)
from contextunity.router.cortex.privacy.masking.tokens import TokenGenerator

logger = get_contextunit_logger(__name__)

# Token regex for safe unmask scanning
TOKEN_PATTERN = r"[A-Z]{2,5}_[a-f0-9]{4,12}"  # nosec B105 — regex pattern, not a password


class MappingStore:
    """Encrypted storage for PII value ↔ token mappings.

    Thread-safe via SQLite's own locking. Session-isolated.

    Args:
        session_id: Isolation boundary (e.g. "tenant-a-session", "chat-abc123").
        db_path: Path to SQLite file. Use ":memory:" for testing.
        encryption: Encryption backend for real values.
        token_style: Token generation strategy.
    """

    def __init__(
        self,
        session_id: str,
        db_path: str | Path = ":memory:",
        encryption: EncryptionBackend | None = None,
        token_style: Literal["random_hex", "uuid", "sequential"] = "random_hex",  # nosec B107
    ) -> None:
        self.session_id = session_id
        self._db_path = str(db_path)
        self._enc = encryption or self._default_encryption()
        self._token_gen = TokenGenerator(style=token_style)
        self._conn = self._connect()
        self._ensure_schema()

    @staticmethod
    def _default_encryption() -> EncryptionBackend:
        """Create the best available encryption backend.

        Uses EphemeralAES256Backend (real encryption) when `cryptography`
        is installed, otherwise falls back to PlaintextBackend with a warning.
        """
        try:
            return EphemeralAES256Backend()
        except ImportError:
            return PlaintextBackend()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _ensure_schema(self) -> None:
        """Create tables if they don't exist."""
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS shield_identity_map (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                real_value_hash TEXT NOT NULL,
                real_value_enc BLOB NOT NULL,
                token TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(session_id, token),
                UNIQUE(session_id, entity_type, real_value_hash)
            );

            CREATE INDEX IF NOT EXISTS idx_shield_map_lookup
                ON shield_identity_map(session_id, entity_type, real_value_hash);

            CREATE INDEX IF NOT EXISTS idx_shield_map_token
                ON shield_identity_map(session_id, token);

            CREATE TABLE IF NOT EXISTS shield_masking_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                operation TEXT NOT NULL CHECK (operation IN ('mask', 'unmask', 'scan', 'destroy')),
                entity_counts TEXT,
                rows_processed INTEGER,
                leaks_detected INTEGER DEFAULT 0,
                performed_at TEXT DEFAULT (datetime('now')),
                performed_by TEXT,
                metadata TEXT
            );
        """)

    @staticmethod
    def _hash(value: str) -> str:
        """SHA-256 hash of a value for lookup (without storing plaintext)."""
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def get_or_create_token(self, real_value: str, entity_type: str, prefix: str) -> str:
        """Return existing token or create a new one. Consistent within session.

        Args:
            real_value: The actual PII value (e.g. "John Doe").
            entity_type: Semantic type (e.g. "doctor").
            prefix: Token prefix (e.g. "DOC").

        Returns:
            Token string like "DOC_7f3a".
        """
        val_hash = self._hash(real_value)

        # Try existing
        row = self._conn.execute(
            """SELECT token FROM shield_identity_map
               WHERE session_id = ? AND entity_type = ? AND real_value_hash = ?""",
            (self.session_id, entity_type, val_hash),
        ).fetchone()

        if row:
            return row[0]

        # Create new token (retry on collision)
        for _attempt in range(10):
            token = self._token_gen.generate(prefix)
            try:
                self._conn.execute(
                    """INSERT INTO shield_identity_map
                       (session_id, entity_type, real_value_hash, real_value_enc, token)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        self.session_id,
                        entity_type,
                        val_hash,
                        self._enc.encrypt(real_value),
                        token,
                    ),
                )
                self._conn.commit()
                return token
            except sqlite3.IntegrityError:
                continue  # token collision, retry

        msg = f"Failed to generate unique token for {entity_type} after 10 attempts"
        raise PlatformServiceError(msg)

    def resolve_token(self, token: str) -> str | None:
        """Return real value for a token, or None if not found."""
        row = self._conn.execute(
            """SELECT real_value_enc FROM shield_identity_map
               WHERE session_id = ? AND token = ?""",
            (self.session_id, token),
        ).fetchone()

        if row:
            return self._enc.decrypt(row[0])
        return None

    def resolve_all_tokens(self, text: str) -> str:
        """Find and replace all tokens in text with real values."""
        import re

        def replacer(match: re.Match[str]) -> str:
            token = match.group(0)
            real = self.resolve_token(token)
            return real if real is not None else token

        return re.sub(TOKEN_PATTERN, replacer, text)

    def get_session_stats(self) -> dict[str, int]:
        """Return counts of masked values per entity_type."""
        rows = self._conn.execute(
            """SELECT entity_type, COUNT(*) FROM shield_identity_map
               WHERE session_id = ? GROUP BY entity_type""",
            (self.session_id,),
        ).fetchall()
        return dict(rows)

    def get_all_real_values_hashed(self) -> set[str]:
        """Return set of all real value hashes (for PostMaskScanner)."""
        rows = self._conn.execute(
            """SELECT real_value_hash FROM shield_identity_map
               WHERE session_id = ?""",
            (self.session_id,),
        ).fetchall()
        return {r[0] for r in rows}

    def destroy_session(self) -> None:
        """Permanently delete all mappings for this session."""
        self._conn.execute(
            "DELETE FROM shield_identity_map WHERE session_id = ?",
            (self.session_id,),
        )
        self.log_audit("destroy")
        self._conn.commit()
        logger.info("Destroyed session: %s", self.session_id)

    def log_audit(
        self,
        operation: MaskingOperation,
        entity_counts: MaskingEntityCounts | None = None,
        rows_processed: int = 0,
        leaks_detected: int = 0,
        metadata: MaskingAuditMetadata | None = None,
    ) -> None:
        """Write an audit log entry."""
        import json

        self._conn.execute(
            """INSERT INTO shield_masking_audit
               (session_id, operation, entity_counts, rows_processed,
                leaks_detected, metadata)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                self.session_id,
                operation,
                json.dumps(entity_counts) if entity_counts else None,
                rows_processed,
                leaks_detected,
                json.dumps(metadata) if metadata else None,
            ),
        )
        self._conn.commit()

    # Backward-compat shim for older callers.
    def _log_audit(
        self,
        operation: MaskingOperation,
        entity_counts: MaskingEntityCounts | None = None,
        rows_processed: int = 0,
        leaks_detected: int = 0,
        metadata: MaskingAuditMetadata | None = None,
    ) -> None:
        self.log_audit(
            operation,
            entity_counts=entity_counts,
            rows_processed=rows_processed,
            leaks_detected=leaks_detected,
            metadata=metadata,
        )

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def __del__(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
