"""Shield policy engine and evaluation rules."""

from __future__ import annotations

import json
import time

from contextunity.core.exceptions import SecurityError, ShieldDecryptionError
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_list
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldPolicyError

from .core import ShieldDBCore
from .models import ProjectPolicy
from .sqlite_access import fetch_one, sql_float, sql_int, sql_text


class ShieldDBPolicyMixin(ShieldDBCore):
    """Policy management operations."""

    def get_policy(self, project_id: str) -> ProjectPolicy | None:
        """Read and parse a project's stored policy.

        Args:
            project_id: Project whose policy is requested.

        Returns:
            Parsed policy, or ``None`` when no policy row exists.

        Raises:
            ShieldPolicyError: If stored permissions or tenant lists are corrupt.
            ShieldDecryptionError: If encrypted policy text cannot be decrypted.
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
        """Apply a complete or incremental project-policy update.

        Incremental permission changes require a readable existing policy.
        A complete replacement can overwrite a corrupted existing policy row,
        but the policy row must already exist in the database. The caller owns
        authorization before reaching this database method.

        Args:
            project_id: Project whose policy row is updated.
            max_ttl_seconds: Replacement maximum session lifetime, if supplied.
            only_permissions: Replace the allowed permission set. Reserved
                administrative permissions are rejected.
            add_allow: Add permissions to the existing set without duplicates.
            remove_allow: Remove permissions from the existing set.
            only_tenants: Replace the project's allowed tenant ceiling.

        Returns:
            The policy read back after the committed update.

        Raises:
            SecurityError: If a replacement or addition grants a reserved
                administrative permission.
            ShieldNotFoundError: If no readable policy row exists for the project.
            ShieldPolicyError: If existing policy data is unreadable during an
                incremental update or the committed policy cannot be read back.
        """
        now = time.time()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = fetch_one(
                conn,
                (
                    "SELECT project_id, max_ttl_seconds, allowed_permissions, "
                    "created_at, updated_at, allowed_tenants FROM project_policies WHERE project_id = ?"
                ),
                (project_id,),
            )
            if row is None:
                raise ShieldNotFoundError(f"No readable policy found for project '{project_id}'")

            try:
                permissions = self._parse_allowed_permissions(project_id, sql_text(row, "allowed_permissions"))
                self._parse_allowed_tenants(project_id, sql_text(row, "allowed_tenants"))
            except (ValueError, ShieldPolicyError, ShieldDecryptionError) as exc:
                if only_permissions is None and only_tenants is None:
                    raise ShieldPolicyError(f"Cannot update policy incrementally: {exc}") from exc
                permissions = ()

            if max_ttl_seconds is not None:
                conn.execute(
                    "UPDATE project_policies SET max_ttl_seconds = ?, updated_at = ? WHERE project_id = ?",
                    (max_ttl_seconds, now, project_id),
                )

            if only_tenants is not None:
                normalized_tenants = [str(t).strip() for t in only_tenants if str(t).strip()]
                conn.execute(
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
                conn.execute(
                    "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                    (json.dumps(normalized), now, project_id),
                )
            elif add_allow or remove_allow:
                allowed = list(permissions)
                if add_allow:
                    normalized_add = [str(a).strip() for a in add_allow if str(a).strip()]
                    if any(
                        a.startswith("admin:") or a.startswith("shield:policy:") or a.startswith("shield:project_key:")
                        for a in normalized_add
                    ):
                        raise SecurityError("Project policy cannot grant reserved administrative permissions")
                    for permission in normalized_add:
                        if permission not in allowed:
                            allowed.append(permission)
                if remove_allow:
                    allowed = [permission for permission in allowed if permission not in remove_allow]
                conn.execute(
                    "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                    (json.dumps(allowed), now, project_id),
                )

            updated_row = fetch_one(
                conn,
                (
                    "SELECT project_id, max_ttl_seconds, allowed_permissions, "
                    "created_at, updated_at, allowed_tenants FROM project_policies WHERE project_id = ?"
                ),
                (project_id,),
            )
            if updated_row is None:
                raise ShieldPolicyError(f"Policy for project '{project_id}' not found after update")
            updated_policy = ProjectPolicy(
                project_id=sql_text(updated_row, "project_id"),
                max_ttl_seconds=sql_int(updated_row, "max_ttl_seconds"),
                allowed_permissions=self._parse_allowed_permissions(
                    project_id, sql_text(updated_row, "allowed_permissions")
                ),
                allowed_tenants=self._parse_allowed_tenants(project_id, sql_text(updated_row, "allowed_tenants")),
                created_at=sql_float(updated_row, "created_at"),
                updated_at=sql_float(updated_row, "updated_at"),
            )
            conn.commit()
            return updated_policy
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
