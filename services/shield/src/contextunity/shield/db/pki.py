"""Module providing Module docstring is missing capabilities."""

from __future__ import annotations

import base64
import json
import os
import re
import time

from contextunity.core import get_contextunit_logger
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldPKIError, ShieldValidationError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .core import ShieldDBCore
from .models import ProjectKeyRecord
from .sqlite_access import fetch_all, fetch_one, sql_bytes, sql_float, sql_int, sql_text

logger = get_contextunit_logger(__name__)

_PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,62}$")


def _validate_project_id(project_id: str) -> None:
    """Ensure project_id is lowercase alphanumeric + hyphens only.

    Args:
        project_id (str): The identifier of the project.

    Raises:
        ValueError: If parameter values are invalid.
    """
    if not _PROJECT_ID_RE.match(project_id):
        raise ShieldValidationError(f"Invalid project_id '{project_id}': must match [a-z0-9][a-z0-9_-]{{0,62}}")


class ShieldDBPKIMixin(ShieldDBCore):
    """PKI and project lifecycle operations."""

    def create_project(
        self,
        project_id: str,
        *,
        hmac_secret: str | None = None,
        permissions: list[str] | None = None,
    ) -> ProjectKeyRecord:
        """Generate Ed25519 keypair for a project and store it.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            ProjectKeyRecord: An instance of ProjectKeyRecord.

        Raises:
            ValueError: If parameter values are invalid.
        """
        _validate_project_id(project_id)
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
            bool: True if the operation was successful, False otherwise.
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
        """Get public key for a project. Returns (public_key_b64, algorithm, kid).

        Args:
            project_id (str): The identifier of the project.

        Returns:
            tuple[str, str, str] | None: An instance of tuple[str, str, str] | None.
        """
        conn = self._conn()
        row = fetch_one(
            conn,
            "SELECT public_key_b64, algorithm, kid FROM project_keys WHERE project_id = ?",
            (project_id,),
        )
        conn.close()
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
            Ed25519PrivateKey | None: An instance of Ed25519PrivateKey | None.
        """
        conn = self._conn()
        row = fetch_one(
            conn,
            "SELECT private_key_encrypted FROM project_keys WHERE project_id = ?",
            (project_id,),
        )
        conn.close()

        if row is None:
            return None
        return self._decrypt_key(sql_bytes(row, "private_key_encrypted"))

    def rotate_key(self, project_id: str) -> ProjectKeyRecord:
        """Rotate Ed25519 keypair for a project.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            ProjectKeyRecord: An instance of ProjectKeyRecord.

        Raises:
            ValueError: If parameter values are invalid.
        """
        conn = self._conn()
        row = fetch_one(
            conn,
            "SELECT rotation_count, hmac_secret_encrypted FROM project_keys WHERE project_id = ?",
            (project_id,),
        )
        if row is None:
            conn.close()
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
        conn.commit()
        conn.close()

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
        """Reset HMAC secret for a project.

        Args:
            project_id (str): The identifier of the project.
            hmac_secret (str | None): The hmac secret parameter.

        Returns:
            str: The resulting string value.

        Raises:
            ValueError: If parameter values are invalid.
        """
        conn = self._conn()
        if fetch_one(conn, "SELECT 1 FROM project_keys WHERE project_id = ?", (project_id,)) is None:
            conn.close()
            raise ShieldNotFoundError(f"Project '{project_id}' not found")

        from contextunity.core.cli.mint import generate_hmac_secret

        secret = hmac_secret if hmac_secret else generate_hmac_secret(urlsafe=True)
        encrypted_hmac = self._encrypt_secret(secret)

        _ = conn.execute(
            "UPDATE project_keys SET hmac_secret_encrypted = ? WHERE project_id = ?",
            (encrypted_hmac, project_id),
        )
        conn.commit()
        conn.close()

        logger.info("ShieldDB: reset HMAC secret for '%s'", project_id)
        return secret

    def set_admin_token(self, project_id: str) -> str:
        """Generate, assign, and return a new admin token for a project.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            str: The resulting string value.

        Raises:
            ValueError: If parameter values are invalid.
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
            bool: True if the operation was successful, False otherwise.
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
        """List all registered projects.

        Returns:
            list[ProjectKeyRecord]: A list of list[ProjectKeyRecord].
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
