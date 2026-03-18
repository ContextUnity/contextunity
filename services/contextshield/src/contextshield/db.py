"""Shield PKI database — per-project Ed25519 key management.

SQLite-backed store for project keypairs, policies, and revoked tokens.
Encrypted at rest with SHIELD_MASTER_KEY (Fernet).

Tables:
- project_keys: Ed25519 keypair per project (private encrypted, public plain)
- project_policies: per-project permission constraints
- revoked_tokens: token revocation registry

Usage:
    db = ShieldDB("/opt/contextshield/data/shield.db", master_key="...")
    db.create_project("nszu", hmac_secret="...")
    pub_b64, kid = db.get_public_key("nszu")
"""

from __future__ import annotations

import base64
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from contextcore import get_context_unit_logger
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

logger = get_context_unit_logger(__name__)


# ── Default permissions for new projects ─────────────────────

DEFAULT_PERMISSIONS: tuple[str, ...] = (
    "tools:register",
    "tools:execute",
    "brain:read",
    "brain:write",
    "router:dispatch",
)


@dataclass
class ProjectPolicy:
    """Per-project policy record."""

    project_id: str
    max_ttl_seconds: int = 86400  # 24h default
    allowed_permissions: tuple[str, ...] = DEFAULT_PERMISSIONS
    denied_permissions: tuple[str, ...] = ()
    created_at: float = 0.0
    updated_at: float = 0.0


@dataclass
class ProjectKeyRecord:
    """Per-project key record."""

    project_id: str
    kid: str
    public_key_b64: str
    algorithm: str = "ed25519"
    hmac_secret: str | None = None  # Present if project also uses HMAC
    created_at: float = 0.0
    rotated_at: float = 0.0
    rotation_count: int = 0


class ShieldDB:
    """SQLite-backed PKI database for Shield.

    All private keys are encrypted with SHIELD_MASTER_KEY using Fernet.
    If no master key is provided, private keys are stored in plaintext
    (appropriate for dev/testing only).
    """

    def __init__(self, db_path: str, *, master_key: str = "") -> None:
        self._db_path = db_path
        self._master_key = master_key
        self._fernet = None

        if master_key:
            from cryptography.fernet import Fernet

            self._fernet = Fernet(master_key.encode() if isinstance(master_key, str) else master_key)
            logger.info("ShieldDB: encryption enabled")
        else:
            logger.warning("ShieldDB: no SHIELD_MASTER_KEY — private keys stored UNENCRYPTED")

        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        """Create tables if they don't exist."""
        conn = self._conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS project_keys (
                project_id TEXT PRIMARY KEY,
                kid TEXT NOT NULL,
                algorithm TEXT NOT NULL DEFAULT 'ed25519',
                public_key_b64 TEXT NOT NULL,
                private_key_encrypted BLOB NOT NULL,
                hmac_secret_encrypted TEXT,
                created_at REAL NOT NULL,
                rotated_at REAL NOT NULL,
                rotation_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS project_policies (
                project_id TEXT PRIMARY KEY,
                max_ttl_seconds INTEGER NOT NULL DEFAULT 86400,
                allowed_permissions TEXT NOT NULL,
                denied_permissions TEXT NOT NULL DEFAULT '[]',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS revoked_tokens (
                revocation_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                revoked_at REAL NOT NULL,
                reason TEXT NOT NULL DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_revoked_project
                ON revoked_tokens(project_id);
        """)
        conn.commit()
        conn.close()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def _encrypt_key(self, private_key: Ed25519PrivateKey) -> bytes:
        """Encrypt private key bytes (PEM) with Fernet."""
        pem = private_key.private_bytes(
            encoding=Encoding.PEM,
            format=PrivateFormat.PKCS8,
            encryption_algorithm=NoEncryption(),
        )
        if self._fernet:
            return self._fernet.encrypt(pem)
        return pem  # Dev: unencrypted

    def _decrypt_key(self, encrypted: bytes) -> Ed25519PrivateKey:
        """Decrypt private key from stored bytes."""
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        if self._fernet:
            pem = self._fernet.decrypt(encrypted)
        else:
            pem = encrypted
        key = load_pem_private_key(pem, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("Stored key is not Ed25519")
        return key

    def _encrypt_secret(self, secret: str) -> str:
        """Encrypt HMAC secret string."""
        if self._fernet:
            return self._fernet.encrypt(secret.encode()).decode()
        return secret

    def _decrypt_secret(self, encrypted: str) -> str:
        """Decrypt HMAC secret string."""
        if self._fernet:
            return self._fernet.decrypt(encrypted.encode()).decode()
        return encrypted

    # ── Project key management ──────────────────────────────────

    def create_project(
        self,
        project_id: str,
        *,
        hmac_secret: str | None = None,
    ) -> ProjectKeyRecord:
        """Generate Ed25519 keypair for a project and store it.

        Also creates a default policy for the project.

        Args:
            project_id: Unique project identifier.
            hmac_secret: Optional HMAC secret to bind (for Open Source mode).

        Returns:
            ProjectKeyRecord with public key info.

        Raises:
            ValueError: If project already exists.
        """
        conn = self._conn()
        existing = conn.execute(
            "SELECT project_id FROM project_keys WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if existing:
            conn.close()
            raise ValueError(f"Project '{project_id}' already exists. Use rotate_key() to rotate.")

        # Generate keypair
        private_key = Ed25519PrivateKey.generate()
        public_key = private_key.public_key()

        # Encode public key as base64 DER
        pub_der = public_key.public_bytes(
            encoding=Encoding.DER,
            format=PublicFormat.SubjectPublicKeyInfo,
        )
        pub_b64 = base64.b64encode(pub_der).decode()

        kid = f"{project_id}:session-v1"
        now = time.time()

        # Encrypt and store
        encrypted_private = self._encrypt_key(private_key)
        encrypted_hmac = self._encrypt_secret(hmac_secret) if hmac_secret else None

        conn.execute(
            """INSERT INTO project_keys
            (project_id, kid, algorithm, public_key_b64, private_key_encrypted,
             hmac_secret_encrypted, created_at, rotated_at, rotation_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (project_id, kid, "ed25519", pub_b64, encrypted_private, encrypted_hmac, now, now, 0),
        )

        # Create default policy
        conn.execute(
            """INSERT OR IGNORE INTO project_policies
            (project_id, max_ttl_seconds, allowed_permissions, denied_permissions,
             created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (project_id, 86400, json.dumps(list(DEFAULT_PERMISSIONS)), json.dumps([]), now, now),
        )

        conn.commit()
        conn.close()

        logger.info("ShieldDB: created project '%s' kid=%s", project_id, kid)

        return ProjectKeyRecord(
            project_id=project_id,
            kid=kid,
            public_key_b64=pub_b64,
            algorithm="ed25519",
            hmac_secret=hmac_secret,
            created_at=now,
            rotated_at=now,
            rotation_count=0,
        )

    def get_public_key(self, project_id: str) -> tuple[str, str, str] | None:
        """Get public key for a project.

        Returns:
            Tuple of (public_key_b64, algorithm, kid) or None if not found.
        """
        conn = self._conn()
        row = conn.execute(
            "SELECT public_key_b64, algorithm, kid FROM project_keys WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()

        if row:
            return row[0], row[1], row[2]
        return None

    def get_private_key(self, project_id: str) -> Ed25519PrivateKey | None:
        """Get decrypted private key for signing (Shield-side only)."""
        conn = self._conn()
        row = conn.execute(
            "SELECT private_key_encrypted FROM project_keys WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()

        if not row:
            return None
        return self._decrypt_key(row[0])

    def rotate_key(self, project_id: str) -> ProjectKeyRecord:
        """Rotate Ed25519 keypair for a project.

        Generates a new keypair, increments kid version, archives old key.

        Returns:
            Updated ProjectKeyRecord.

        Raises:
            ValueError: If project doesn't exist.
        """
        conn = self._conn()
        row = conn.execute(
            "SELECT rotation_count, hmac_secret_encrypted FROM project_keys WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if not row:
            conn.close()
            raise ValueError(f"Project '{project_id}' not found")

        rotation_count = row[0] + 1

        # Generate new keypair
        private_key = Ed25519PrivateKey.generate()
        public_key = private_key.public_key()

        pub_der = public_key.public_bytes(
            encoding=Encoding.DER,
            format=PublicFormat.SubjectPublicKeyInfo,
        )
        pub_b64 = base64.b64encode(pub_der).decode()

        kid = f"{project_id}:session-v{rotation_count + 1}"
        now = time.time()

        encrypted_private = self._encrypt_key(private_key)

        conn.execute(
            """UPDATE project_keys
            SET kid = ?, public_key_b64 = ?, private_key_encrypted = ?,
                rotated_at = ?, rotation_count = ?
            WHERE project_id = ?""",
            (kid, pub_b64, encrypted_private, now, rotation_count, project_id),
        )
        conn.commit()
        conn.close()

        logger.info(
            "ShieldDB: rotated key for '%s' → kid=%s (rotation #%d)",
            project_id,
            kid,
            rotation_count,
        )

        return ProjectKeyRecord(
            project_id=project_id,
            kid=kid,
            public_key_b64=pub_b64,
            algorithm="ed25519",
            created_at=0.0,  # Not fetched
            rotated_at=now,
            rotation_count=rotation_count,
        )

    def list_projects(self) -> list[ProjectKeyRecord]:
        """List all registered projects."""
        conn = self._conn()
        rows = conn.execute(
            "SELECT project_id, kid, algorithm, public_key_b64, created_at, rotated_at, rotation_count "
            "FROM project_keys ORDER BY project_id"
        ).fetchall()
        conn.close()

        return [
            ProjectKeyRecord(
                project_id=r[0],
                kid=r[1],
                algorithm=r[2],
                public_key_b64=r[3],
                created_at=r[4],
                rotated_at=r[5],
                rotation_count=r[6],
            )
            for r in rows
        ]

    # ── Policy management ───────────────────────────────────────

    def get_policy(self, project_id: str) -> ProjectPolicy | None:
        """Get policy for a project."""
        conn = self._conn()
        row = conn.execute(
            "SELECT project_id, max_ttl_seconds, allowed_permissions, denied_permissions, "
            "created_at, updated_at FROM project_policies WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()

        if not row:
            return None

        return ProjectPolicy(
            project_id=row[0],
            max_ttl_seconds=row[1],
            allowed_permissions=tuple(json.loads(row[2])),
            denied_permissions=tuple(json.loads(row[3])),
            created_at=row[4],
            updated_at=row[5],
        )

    def update_policy(
        self,
        project_id: str,
        *,
        max_ttl_seconds: int | None = None,
        deny_permission: str | None = None,
        only_permissions: list[str] | None = None,
    ) -> ProjectPolicy:
        """Update policy for a project.

        Args:
            project_id: Project to update.
            max_ttl_seconds: New max TTL.
            deny_permission: Add a permission to denied list.
            only_permissions: Set allowed permissions (whitelist).

        Returns:
            Updated ProjectPolicy.
        """
        policy = self.get_policy(project_id)
        if not policy:
            raise ValueError(f"No policy found for project '{project_id}'")

        now = time.time()
        conn = self._conn()

        if max_ttl_seconds is not None:
            conn.execute(
                "UPDATE project_policies SET max_ttl_seconds = ?, updated_at = ? WHERE project_id = ?",
                (max_ttl_seconds, now, project_id),
            )

        if deny_permission:
            denied = list(policy.denied_permissions) + [deny_permission]
            conn.execute(
                "UPDATE project_policies SET denied_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(denied), now, project_id),
            )

        if only_permissions is not None:
            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(only_permissions), now, project_id),
            )

        conn.commit()
        conn.close()

        return self.get_policy(project_id)  # type: ignore

    # ── Token revocation ────────────────────────────────────────

    def revoke_project_tokens(self, project_id: str, reason: str = "") -> int:
        """Revoke all tokens for a project.

        Returns count of revocation entries created.
        """
        now = time.time()
        revocation_id = f"{project_id}:{int(now)}"

        conn = self._conn()
        conn.execute(
            "INSERT INTO revoked_tokens (revocation_id, project_id, revoked_at, reason) VALUES (?, ?, ?, ?)",
            (revocation_id, project_id, now, reason),
        )
        conn.commit()
        conn.close()

        logger.info("ShieldDB: revoked tokens for '%s' (reason: %s)", project_id, reason or "none")
        return 1

    def is_revoked(self, revocation_id: str) -> bool:
        """Check if a token's revocation_id is in the revoked list."""
        conn = self._conn()
        row = conn.execute(
            "SELECT 1 FROM revoked_tokens WHERE revocation_id = ?",
            (revocation_id,),
        ).fetchone()
        conn.close()
        return row is not None

    def cleanup_old_keys(self, max_age_days: int = 90) -> int:
        """Cleanup archived rotated keys older than max_age_days.

        Note: This only removes revocation entries, not project keys.
        """
        cutoff = time.time() - (max_age_days * 86400)
        conn = self._conn()
        cursor = conn.execute(
            "DELETE FROM revoked_tokens WHERE revoked_at < ?",
            (cutoff,),
        )
        count = cursor.rowcount
        conn.commit()
        conn.close()

        if count:
            logger.info("ShieldDB: cleaned up %d old revocation entries", count)
        return count


__all__ = [
    "ShieldDB",
    "ProjectKeyRecord",
    "ProjectPolicy",
    "DEFAULT_PERMISSIONS",
]
