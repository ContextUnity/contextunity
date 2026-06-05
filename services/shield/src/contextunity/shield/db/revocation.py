"""Module providing Module docstring is missing capabilities."""

from __future__ import annotations

import time

from contextunity.core import get_contextunit_logger

from .core import ShieldDBCore
from .sqlite_access import fetch_one

logger = get_contextunit_logger(__name__)


class ShieldDBRevocationMixin(ShieldDBCore):
    """Token revocation management operations."""

    def revoke_project_tokens(self, project_id: str, reason: str = "") -> int:
        """Revoke all tokens for a project. Returns count of revocation entries created.

        Args:
            project_id (str): The identifier of the project.
            reason (str): The reason parameter.

        Returns:
            int: The resulting integer value.
        """
        now = time.time()
        revocation_id = f"{project_id}:{int(now)}"

        conn = self._conn()
        _ = conn.execute(
            "INSERT INTO revoked_tokens (revocation_id, project_id, revoked_at, reason) VALUES (?, ?, ?, ?)",
            (revocation_id, project_id, now, self._encrypt_string(reason)),
        )
        conn.commit()
        conn.close()

        logger.info("ShieldDB: revoked tokens for '%s' (reason: %s)", project_id, reason or "none")
        return 1

    def is_revoked(self, revocation_id: str) -> bool:
        """Check if a token's revocation_id is in the revoked list.

        Args:
            revocation_id (str): The revocation id parameter.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        conn = self._conn()
        row = fetch_one(
            conn,
            "SELECT 1 FROM revoked_tokens WHERE revocation_id = ?",
            (revocation_id,),
        )
        conn.close()
        return row is not None

    def cleanup_old_keys(self, max_age_days: int = 90) -> int:
        """Cleanup archived rotated keys older than max_age_days.

        Args:
            max_age_days (int): The max age days parameter.

        Returns:
            int: The resulting integer value.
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
