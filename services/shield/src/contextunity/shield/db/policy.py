"""Shield policy engine and evaluation rules."""

from __future__ import annotations

import json
import time

from contextunity.core.exceptions import SecurityError
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_list
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldPolicyError

from .core import ShieldDBCore
from .models import ProjectPolicy
from .sqlite_access import fetch_one, sql_float, sql_int, sql_text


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
        row = fetch_one(
            conn,
            (
                "SELECT project_id, max_ttl_seconds, allowed_permissions, "
                "created_at, updated_at, allowed_tenants FROM project_policies WHERE project_id = ?"
            ),
            (project_id,),
        )
        conn.close()

        if row is None:
            return None

        raw_perms = sql_text(row, "allowed_permissions")
        perms = self._parse_allowed_permissions(project_id, raw_perms)
        tenants = self._parse_allowed_tenants(project_id, sql_text(row, "allowed_tenants"))

        return ProjectPolicy(
            project_id=sql_text(row, "project_id"),
            max_ttl_seconds=sql_int(row, "max_ttl_seconds"),
            allowed_permissions=perms,
            allowed_tenants=tenants,
            created_at=sql_float(row, "created_at"),
            updated_at=sql_float(row, "updated_at"),
        )

    def _parse_allowed_permissions(self, project_id: str, raw_perms: str) -> tuple[str, ...]:
        """Parse allowed_permissions JSON (plaintext or legacy encrypted)."""
        try:
            loaded_obj: object = json_loads(raw_perms)
        except ValueError:
            decrypted = self._decrypt_string(raw_perms)
            try:
                loaded_obj = json_loads(decrypted)
            except ValueError:
                if raw_perms.startswith("gAAAAA"):
                    raise ShieldPolicyError(
                        f"Policy for '{project_id}' is legacy-encrypted. Provide SHIELD_MASTER_KEY to read or use --set to overwrite into plaintext in DB."
                    )
                raise ShieldPolicyError(f"Corrupted permissions array for '{project_id}'")

        if not is_object_list(loaded_obj):
            raise ShieldPolicyError(f"Corrupted permissions array for '{project_id}'")
        result: list[str] = []
        for entry in loaded_obj:
            if isinstance(entry, str):
                result.append(entry)
        return tuple(result)

    def _parse_allowed_tenants(self, project_id: str, raw_tenants: str) -> tuple[str, ...]:
        """Parse allowed_tenants JSON (new column — always plaintext, no legacy form)."""
        try:
            loaded_obj: object = json_loads(raw_tenants) if raw_tenants else []
        except ValueError:
            raise ShieldPolicyError(f"Corrupted allowed_tenants array for '{project_id}'")

        if not is_object_list(loaded_obj):
            raise ShieldPolicyError(f"Corrupted allowed_tenants array for '{project_id}'")
        result: list[str] = []
        for entry in loaded_obj:
            if isinstance(entry, str) and entry:
                result.append(entry)
        return tuple(result)

    def update_policy(
        self,
        project_id: str,
        *,
        max_ttl_seconds: int | None = None,
        only_permissions: list[str] | None = None,
        add_allow: list[str] | None = None,
        remove_allow: list[str] | None = None,
        only_tenants: list[str] | None = None,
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
        full_overwrite_requested = only_permissions is not None or only_tenants is not None
        try:
            policy = self.get_policy(project_id)
        except ValueError as e:
            if not full_overwrite_requested:
                # If we are doing incremental updates, we must be able to read existing policy
                raise ShieldPolicyError(f"Cannot update policy incrementally: {e}")
            policy = None

        if not policy and not full_overwrite_requested:
            raise ShieldNotFoundError(f"No readable policy found for project '{project_id}'")

        now = time.time()
        conn = self._conn()

        if max_ttl_seconds is not None:
            _ = conn.execute(
                "UPDATE project_policies SET max_ttl_seconds = ?, updated_at = ? WHERE project_id = ?",
                (max_ttl_seconds, now, project_id),
            )

        if only_tenants is not None:
            # Admin-only grant of cross-tenant scope (v1alpha7 Phase E1). This is
            # the "separate platform-admin workflow" that mints a project's
            # allowed_tenants ceiling — issue_session_token clamps requested
            # session-token tenants to this set unioned with {project_id}.
            # No wildcards, no self-declaration from the manifest.
            normalized_tenants = [str(t).strip() for t in only_tenants if str(t).strip()]
            _ = conn.execute(
                "UPDATE project_policies SET allowed_tenants = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(normalized_tenants), now, project_id),
            )

        if only_permissions is not None:
            normalized = [str(p).strip() for p in only_permissions if str(p).strip()]
            if any(
                p.startswith("admin:") or p.startswith("shield:policy:") or p.startswith("shield:project_key:")
                for p in normalized
            ):
                raise SecurityError("Project policy cannot grant reserved administrative permissions")
            _ = conn.execute(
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

            _ = conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(allowed), now, project_id),
            )

        conn.commit()
        conn.close()

        updated_policy = self.get_policy(project_id)
        if updated_policy is None:
            raise ShieldPolicyError(f"Policy for project '{project_id}' not found after update")
        return updated_policy
