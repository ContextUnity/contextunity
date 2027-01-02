"""Persist project signing keys, admin credentials, and lifecycle metadata."""

from __future__ import annotations

import base64
import json
import math
import os
import re
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass

from contextunity.core import get_contextunit_logger
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldPKIError, ShieldValidationError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .core import ShieldDBCore
from .models import ProjectKeyRecord
from .sqlite_access import fetch_all, fetch_one, sql_bytes, sql_float, sql_int, sql_text

logger = get_contextunit_logger(__name__)

_PROJECT_ID_RE = re.compile(r"[a-z0-9][a-z0-9_\-]{0,62}")


@dataclass(frozen=True, slots=True)
class ProjectSigningKey:
    """A project's private key with the key id stored in the same row."""

    private_key: Ed25519PrivateKey
    kid: str


def is_valid_project_id(project_id: str) -> bool:
    """Return whether the whole string is a well-formed project identifier."""
    return _PROJECT_ID_RE.fullmatch(project_id) is not None


def _validate_project_id(project_id: str) -> None:
    """Require a lowercase project identifier with digits, underscores, or hyphens.

    Args:
        project_id: Identifier to validate against ``_PROJECT_ID_RE``.

    Raises:
        ShieldValidationError: If the identifier has an invalid character or length.
    """
    if not is_valid_project_id(project_id):
        raise ShieldValidationError(f"Invalid project_id '{project_id}': must match [a-z0-9][a-z0-9_-]{{0,62}}")


_HMAC_SECRET_MIN_LENGTH = 32
_HMAC_SECRET_MIN_DISTINCT = 10
_HMAC_SECRET_MIN_ENTROPY_BITS = 3.0


def validate_hmac_secret(secret: str) -> None:
    """Require a caller-supplied HMAC secret to be long and varied enough to resist guessing.

    Args:
        secret: Plaintext secret; the raised message never contains it.

    Raises:
        ShieldValidationError: If the secret is too short, uses too few distinct
            characters, or has a character distribution below the Shannon entropy floor.
    """
    length = len(secret)
    if length < _HMAC_SECRET_MIN_LENGTH:
        raise ShieldValidationError(f"HMAC secret must have at least {_HMAC_SECRET_MIN_LENGTH} characters")
    counts = Counter(secret).values()
    entropy = -sum(count / length * math.log2(count / length) for count in counts)
    if len(counts) < _HMAC_SECRET_MIN_DISTINCT or entropy < _HMAC_SECRET_MIN_ENTROPY_BITS:
        raise ShieldValidationError("HMAC secret is too predictable: use a randomly generated value")


class ShieldDBPKIMixin(ShieldDBCore):
    """PKI and project lifecycle operations."""

    def create_project(
        self,
        project_id: str,
        *,
        hmac_secret: str | None = None,
        permissions: list[str] | None = None,
    ) -> ProjectKeyRecord:
        """Create project signing keys, default policy, and an admin credential.

        Args:
            project_id: Validated project identifier.
            hmac_secret: Optional secret encrypted and stored in the key record.
            permissions: Initial policy permission allowlist.

        Returns:
            New public key metadata and the one-time admin token.

        Raises:
            ShieldValidationError: If the project identifier is invalid or the HMAC secret is empty.
            ShieldPKIError: If the project already exists.
        """
        _validate_project_id(project_id)
        if hmac_secret == "":
            raise ShieldValidationError("HMAC secret must not be empty")
        conn = self._conn()
        if fetch_one(conn, "SELECT project_id FROM project_keys WHERE project_id = ?", (project_id,)) is not None:
            conn.close()
            raise ShieldPKIError(f"Project '{project_id}' already exists. Use rotate_key() to rotate.")

        # Generate keypair
        private_key = Ed25519PrivateKey.generate()
        public_key = private_key.public_key()
        pub_der = public_key.public_bytes(
            encoding=Encoding.DER,
            format=PublicFormat.SubjectPublicKeyInfo,
        )
        pub_b64 = base64.b64encode(pub_der).decode()
        kid = f"{project_id}:session-v1"
        now = time.time()

        encrypted_private = self._encrypt_key(private_key)
        encrypted_hmac = self._encrypt_secret(hmac_secret) if hmac_secret else None

        raw_token_bytes = os.urandom(32)
        token_b64 = base64.b64encode(raw_token_bytes).decode()
        admin_token = f"shield-admin:{project_id}:{token_b64}"
        from contextunity.shield.token_hash import hash_admin_token

        admin_token_hash = hash_admin_token(admin_token)

        _ = conn.execute(
            """INSERT INTO project_keys
            (project_id, kid, algorithm, public_key_b64, private_key_encrypted,
             hmac_secret_encrypted, admin_token_hash, created_at, rotated_at, rotation_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (project_id, kid, "ed25519", pub_b64, encrypted_private, encrypted_hmac, admin_token_hash, now, now, 0),
        )

        _ = conn.execute(
            """INSERT OR IGNORE INTO project_policies
            (project_id, max_ttl_seconds, allowed_permissions,
             created_at, updated_at, allowed_tenants)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (
                project_id,
                3600,
                json.dumps(permissions or []),
                now,
                now,
                json.dumps([]),
            ),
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
            admin_token=admin_token,
            admin_token_hash=admin_token_hash,
            created_at=now,
            rotated_at=now,
            rotation_count=0,
        )

    def delete_project(self, project_id: str) -> bool:
        """Delete a project and all associated keys and policies.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            ``True`` if the project existed and its keys and policy were deleted;
            ``False`` if no project existed.
        """
        conn = self._conn()
        if fetch_one(conn, "SELECT 1 FROM project_keys WHERE project_id = ?", (project_id,)) is None:
            conn.close()
            return False

        _ = conn.execute("DELETE FROM project_keys WHERE project_id = ?", (project_id,))
        _ = conn.execute("DELETE FROM project_policies WHERE project_id = ?", (project_id,))
        conn.commit()
        conn.close()

        logger.info("ShieldDB: deleted project '%s'", project_id)
        return True

    def get_public_key(self, project_id: str) -> tuple[str, str, str] | None:
        """Read a project's public verification key metadata.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            ``(public_key_b64, algorithm, kid)``, or ``None`` for an unknown project.
        """
        with closing(self._conn()) as conn:
            row = fetch_one(
                conn,
                "SELECT public_key_b64, algorithm, kid FROM project_keys WHERE project_id = ?",
                (project_id,),
            )
        if row is not None:
            return (
                sql_text(row, "public_key_b64"),
                sql_text(row, "algorithm"),
                sql_text(row, "kid"),
            )
        return None

    def get_private_key(self, project_id: str) -> Ed25519PrivateKey | None:
        """Get decrypted private key for signing (Shield-side only).

        Args:
            project_id (str): The identifier of the project.

        Returns:
            Decrypted Ed25519 signing key, or ``None`` for an unknown project.
        """
        signing_key = self.get_signing_key(project_id)
        return signing_key.private_key if signing_key is not None else None

    def get_signing_key(self, project_id: str) -> ProjectSigningKey | None:
        """Read the decrypted signing key and its key id from one row snapshot.

        Args:
            project_id: Project whose signing key is read.

        Returns:
            Matching private key and key id, or ``None`` for an unknown project.

        Raises:
            ShieldDecryptionError: If the stored private key cannot be decrypted.
        """
        with closing(self._conn()) as conn:
            row = fetch_one(
                conn,
                "SELECT kid, private_key_encrypted FROM project_keys WHERE project_id = ?",
                (project_id,),
            )
        if row is None:
            return None
        return ProjectSigningKey(
            private_key=self._decrypt_key(sql_bytes(row, "private_key_encrypted")), kid=sql_text(row, "kid")
        )

    def rotate_key(self, project_id: str) -> ProjectKeyRecord:
        """Replace a project's Ed25519 keypair and increment its key version.

        The version read and the key update share one write transaction, so
        concurrent rotations from any process produce consecutive versions.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            Public metadata for the new key version, without private key material.

        Raises:
            ShieldNotFoundError: If the project does not exist.
        """
        with closing(self._conn()) as conn, conn:
            _ = conn.execute("BEGIN IMMEDIATE")
            row = fetch_one(conn, "SELECT rotation_count FROM project_keys WHERE project_id = ?", (project_id,))
            if row is None:
                raise ShieldNotFoundError(f"Project '{project_id}' not found")
            rotation_count = sql_int(row, "rotation_count") + 1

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

            _ = conn.execute(
                """UPDATE project_keys
                SET kid = ?, public_key_b64 = ?, private_key_encrypted = ?,
                    rotated_at = ?, rotation_count = ?
                WHERE project_id = ?""",
                (kid, pub_b64, encrypted_private, now, rotation_count, project_id),
            )

        logger.info("ShieldDB: rotated key for '%s' \u2192 kid=%s (rotation #%d)", project_id, kid, rotation_count)

        return ProjectKeyRecord(
            project_id=project_id,
            kid=kid,
            public_key_b64=pub_b64,
            algorithm="ed25519",
            created_at=0.0,
            rotated_at=now,
            rotation_count=rotation_count,
        )

    def reset_hmac(self, project_id: str, hmac_secret: str | None = None) -> str:
        """Replace a project's HMAC secret and return its plaintext value.

        Args:
            project_id (str): The identifier of the project.
            hmac_secret: Replacement secret; ``None`` generates a fresh URL-safe secret.

        Returns:
            Replacement secret stored encrypted when a master key is configured.

        Raises:
            ShieldValidationError: If a supplied secret fails ``validate_hmac_secret``.
            ShieldNotFoundError: If the project does not exist.
        """
        if hmac_secret is not None:
            validate_hmac_secret(hmac_secret)
        with closing(self._conn()) as conn, conn:
            if fetch_one(conn, "SELECT 1 FROM project_keys WHERE project_id = ?", (project_id,)) is None:
                raise ShieldNotFoundError(f"Project '{project_id}' not found")

            from contextunity.core.cli.mint import generate_hmac_secret

            secret = hmac_secret if hmac_secret is not None else generate_hmac_secret(urlsafe=True)
            _ = conn.execute(
                "UPDATE project_keys SET hmac_secret_encrypted = ? WHERE project_id = ?",
                (self._encrypt_secret(secret), project_id),
            )

        logger.info("ShieldDB: reset HMAC secret for '%s'", project_id)
        return secret

    def set_admin_token(self, project_id: str) -> str:
        """Replace a project's admin token and store only its hash.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            New plaintext admin token for the caller to retain.

        Raises:
            ShieldValidationError: If the project identifier is malformed.
            ShieldNotFoundError: If the project does not exist.
        """
        _validate_project_id(project_id)
        conn = self._conn()
        if fetch_one(conn, "SELECT 1 FROM project_keys WHERE project_id = ?", (project_id,)) is None:
            conn.close()
            raise ShieldNotFoundError(f"Project '{project_id}' not found")

        raw_token_bytes = os.urandom(32)
        token_b64 = base64.b64encode(raw_token_bytes).decode()
        admin_token = f"shield-admin:{project_id}:{token_b64}"
        from contextunity.shield.token_hash import hash_admin_token

        admin_token_hash = hash_admin_token(admin_token)

        _ = conn.execute(
            "UPDATE project_keys SET admin_token_hash = ? WHERE project_id = ?", (admin_token_hash, project_id)
        )
        conn.commit()
        conn.close()

        logger.info("ShieldDB: set new admin token for '%s'", project_id)
        return admin_token

    def delete_admin_token(self, project_id: str) -> bool:
        """Revoke the admin token for a project.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            ``True`` if the project exists and its admin token hash was cleared;
            ``False`` if the project does not exist.
        """
        conn = self._conn()
        if fetch_one(conn, "SELECT 1 FROM project_keys WHERE project_id = ?", (project_id,)) is None:
            conn.close()
            return False

        _ = conn.execute("UPDATE project_keys SET admin_token_hash = NULL WHERE project_id = ?", (project_id,))
        conn.commit()
        conn.close()

        logger.info("ShieldDB: revoked admin token for '%s'", project_id)
        return True

    def list_projects(self) -> list[ProjectKeyRecord]:
        """List projects with public key and rotation metadata only.

        Returns:
            Project records ordered by project identifier; no private keys,
            HMAC secrets, or admin tokens are selected.
        """
        conn = self._conn()
        rows = fetch_all(
            conn,
            (
                "SELECT project_id, kid, algorithm, public_key_b64, created_at, rotated_at, rotation_count "
                "FROM project_keys ORDER BY project_id"
            ),
        )
        conn.close()
        records: list[ProjectKeyRecord] = []
        for row in rows:
            records.append(
                ProjectKeyRecord(
                    project_id=sql_text(row, "project_id"),
                    kid=sql_text(row, "kid"),
                    algorithm=sql_text(row, "algorithm"),
                    public_key_b64=sql_text(row, "public_key_b64"),
                    created_at=sql_float(row, "created_at"),
                    rotated_at=sql_float(row, "rotated_at"),
                    rotation_count=sql_int(row, "rotation_count"),
                )
            )
        return records
