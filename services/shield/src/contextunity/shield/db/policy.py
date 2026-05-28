"""Shield policy engine and evaluation rules."""

from __future__ import annotations

import json
import time

from contextunity.core.exceptions import SecurityError
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldPolicyError

from .core import ShieldDBCore
from .models import ProjectPolicy


class ShieldDBPolicyMixin(ShieldDBCore):
    """Policy management operations."""

    def get_policy(self, project_id: str) -> ProjectPolicy | None:
        """Get policy for a project.

        Args:
            project_id (str): The identifier of the project.

        Returns:
            ProjectPolicy | None: An instance of ProjectPolicy | None.

        Raises:
            ValueError: If parameter values are invalid.
        """
        conn = self._conn()
        row = conn.execute(
            "SELECT project_id, max_ttl_seconds, allowed_permissions, "
            "created_at, updated_at FROM project_policies WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()

        if not row:
            return None

        raw_perms = row[2]
        try:
            # First try parsing it directly (new plaintext format)
            perms = json.loads(raw_perms)
        except json.JSONDecodeError:
            # It might be legacy encrypted format
            decrypted = self._decrypt_string(raw_perms)
            try:
                perms = json.loads(decrypted)
            except json.JSONDecodeError:
                if raw_perms.startswith("gAAAAA"):
                    raise ShieldPolicyError(
                        f"Policy for '{project_id}' is legacy-encrypted. Provide SHIELD_MASTER_KEY to read or use --set to overwrite into plaintext in DB."
                    )
                raise ShieldPolicyError(f"Corrupted permissions array for '{project_id}'")

        return ProjectPolicy(
            project_id=row[0],
            max_ttl_seconds=row[1],
            allowed_permissions=tuple(perms),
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
            project_id (str): The identifier of the project.

        Returns:
            ProjectPolicy: An instance of ProjectPolicy.

        Raises:
            SecurityError: If security credentials fail or permissions are insufficient.
            ValueError: If parameter values are invalid.
        """
        try:
            policy = self.get_policy(project_id)
        except ValueError as e:
            if only_permissions is None:
                # If we are doing incremental updates, we must be able to read existing policy
                raise ShieldPolicyError(f"Cannot update policy incrementally: {e}")
            policy = None

        if not policy and only_permissions is None:
            raise ShieldNotFoundError(f"No readable policy found for project '{project_id}'")

        now = time.time()
        conn = self._conn()

        if max_ttl_seconds is not None:
            conn.execute(
                "UPDATE project_policies SET max_ttl_seconds = ?, updated_at = ? WHERE project_id = ?",
                (max_ttl_seconds, now, project_id),
            )

        if only_permissions is not None:
            normalized = [str(p).strip() for p in only_permissions if str(p).strip()]
            if any(
                p.startswith("admin:") or p.startswith("shield:policy:") or p.startswith("shield:project_key:")
                for p in normalized
            ):
                raise SecurityError("Project policy cannot grant reserved administrative permissions")
            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(normalized), now, project_id),
            )
        elif add_allow or remove_allow:
            if policy is None:
                raise ShieldNotFoundError(f"No readable policy found for project '{project_id}'")
            allowed = list(policy.allowed_permissions)
            if add_allow:
                normalized_add = [str(a).strip() for a in add_allow if str(a).strip()]
                if any(
                    a.startswith("admin:") or a.startswith("shield:policy:") or a.startswith("shield:project_key:")
                    for a in normalized_add
                ):
                    raise SecurityError("Project policy cannot grant reserved administrative permissions")
                for a in normalized_add:
                    if a not in allowed:
                        allowed.append(a)
            if remove_allow:
                for r in remove_allow:
                    if r in allowed:
                        allowed.remove(r)

            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(allowed), now, project_id),
            )

        conn.commit()
        conn.close()

        updated_policy = self.get_policy(project_id)
        if updated_policy is None:
            raise ShieldPolicyError(f"Policy for project '{project_id}' not found after update")
        return updated_policy
