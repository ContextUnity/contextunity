from __future__ import annotations

import json
import time

from .core import ShieldDBCore
from .models import ProjectPolicy


class ShieldDBPolicyMixin(ShieldDBCore):
    """Policy management operations."""

    def get_policy(self, project_id: str) -> ProjectPolicy | None:
        """Get policy for a project."""
        conn = self._conn()
        row = conn.execute(
            "SELECT project_id, max_ttl_seconds, allowed_permissions, "
            "created_at, updated_at FROM project_policies WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()

        if not row:
            return None

        return ProjectPolicy(
            project_id=row[0],
            max_ttl_seconds=row[1],
            allowed_permissions=tuple(json.loads(self._decrypt_string(row[2]))),
            created_at=row[3],
            updated_at=row[4],
        )

    def update_policy(
        self,
        project_id: str,
        *,
        max_ttl_seconds: int | None = None,
        only_permissions: list[str] | None = None,
        add_allow: list[str] | None = None,
        remove_allow: list[str] | None = None,
    ) -> ProjectPolicy:
        """Update policy for a project.

        Args:
            project_id: Project to update.
            max_ttl_seconds: New max TTL.
            only_permissions: Set allowed permissions (whitelist). Overwrites all.
            add_allow: Add permissions to the allowed list incrementally.
            remove_allow: Remove permissions from the allowed list incrementally.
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

        if only_permissions is not None:
            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (self._encrypt_string(json.dumps(only_permissions)), now, project_id),
            )
        elif add_allow or remove_allow:
            allowed = list(policy.allowed_permissions)
            if add_allow:
                for a in add_allow:
                    if a not in allowed:
                        allowed.append(a)
            if remove_allow:
                for r in remove_allow:
                    if r in allowed:
                        allowed.remove(r)

            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (self._encrypt_string(json.dumps(allowed)), now, project_id),
            )

        conn.commit()
        conn.close()

        return self.get_policy(project_id)  # type: ignore
