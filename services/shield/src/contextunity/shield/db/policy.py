"""Shield policy engine and evaluation rules."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterable
from contextlib import closing
from enum import StrEnum
from typing import Literal

from contextunity.core.exceptions import SecurityError, ShieldDecryptionError
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_list
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldPolicyError

from .core import ShieldDBCore
from .models import ProjectPolicy
from .sqlite_access import fetch_one, sql_float, sql_int, sql_text

RESERVED_PERMISSION_PREFIXES = ("admin:", "shield:policy:", "shield:project_key:")


class PolicyCeilingField(StrEnum):
    """Policy set that a project admin may preserve or narrow."""

    PERMISSIONS = "permissions"
    TENANTS = "tenants"


def _normalized_entries(entries: Iterable[str]) -> list[str]:
    return [stripped for entry in entries if (stripped := str(entry).strip())]


def _grantable_permissions(entries: Iterable[str]) -> list[str]:
    normalized = _normalized_entries(entries)
    if any(entry.startswith(RESERVED_PERMISSION_PREFIXES) for entry in normalized):
        raise SecurityError("Project policy cannot grant reserved administrative permissions")
    return normalized


def _next_permissions(
    current: tuple[str, ...], only: list[str] | None, add: list[str] | None, remove: list[str] | None
) -> list[str] | None:
    """Resolve the requested permission set, or ``None`` when permissions do not change."""
    if only is not None:
        return _grantable_permissions(only)
    if not add and not remove:
        return None
    allowed = list(current)
    for permission in _grantable_permissions(add or []):
        if permission not in allowed:
            allowed.append(permission)
    return [permission for permission in allowed if permission not in (remove or [])]


def _set_policy_column(
    conn: sqlite3.Connection,
    project_id: str,
    column: Literal["max_ttl_seconds", "allowed_permissions", "allowed_tenants"],
    value: int | list[str],
) -> None:
    stored = json.dumps(value) if isinstance(value, list) else value
    _ = conn.execute(
        f"UPDATE project_policies SET {column} = ?, updated_at = ? WHERE project_id = ?",
        (stored, time.time(), project_id),
    )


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
        with closing(self._conn()) as conn:
            return self._read_policy(conn, project_id)

    def _read_policy(self, conn: sqlite3.Connection, project_id: str) -> ProjectPolicy | None:
        row = fetch_one(
            conn,
            (
                "SELECT project_id, max_ttl_seconds, allowed_permissions, "
                "created_at, updated_at, allowed_tenants FROM project_policies WHERE project_id = ?"
            ),
            (project_id,),
        )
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

    def _read_updated_policy(self, conn: sqlite3.Connection, project_id: str) -> ProjectPolicy:
        updated = self._read_policy(conn, project_id)
        if updated is None:
            raise ShieldPolicyError(f"Policy for project '{project_id}' not found after update")
        return updated

    def narrow_policy(
        self, project_id: str, field: PolicyCeilingField, requested: list[str]
    ) -> ProjectPolicy | tuple[str, ...]:
        """Replace one policy set with a subset of its stored ceiling.

        The ceiling read and the write share one write transaction, so no other
        connection can change the ceiling between them.

        Args:
            project_id: Project whose policy is narrowed; its own id is always
                within the tenant ceiling.
            field: Policy set to replace.
            requested: Complete replacement set.

        Returns:
            The stored policy, or the sorted entries that exceed the ceiling, in
            which case nothing is written.

        Raises:
            SecurityError: If a permission is a reserved administrative permission.
            ShieldNotFoundError: If nothing exceeds the ceiling and no policy row exists.
            ShieldPolicyError: If the stored policy is unreadable.
        """
        narrows_permissions = field is PolicyCeilingField.PERMISSIONS
        entries = _grantable_permissions(requested) if narrows_permissions else _normalized_entries(requested)
        with closing(self._conn()) as conn, conn:
            _ = conn.execute("BEGIN IMMEDIATE")
            current = self._read_policy(conn, project_id)
            if narrows_permissions:
                ceiling = set(current.allowed_permissions if current else ())
            else:
                ceiling = {project_id, *(current.allowed_tenants if current else ())}
            if widened := sorted(set(entries) - ceiling):
                return tuple(widened)
            if current is None:
                raise ShieldNotFoundError(f"No readable policy found for project '{project_id}'")
            column = "allowed_permissions" if narrows_permissions else "allowed_tenants"
            _set_policy_column(conn, project_id, column, entries)
            return self._read_updated_policy(conn, project_id)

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
        with closing(self._conn()) as conn, conn:
            _ = conn.execute("BEGIN IMMEDIATE")
            try:
                current = self._read_policy(conn, project_id)
                if current is None:
                    raise ShieldNotFoundError(f"No readable policy found for project '{project_id}'")
                permissions = current.allowed_permissions
            except (ValueError, ShieldPolicyError, ShieldDecryptionError) as exc:
                if only_permissions is None and only_tenants is None:
                    raise ShieldPolicyError(f"Cannot update policy incrementally: {exc}") from exc
                permissions = ()

            if max_ttl_seconds is not None:
                _set_policy_column(conn, project_id, "max_ttl_seconds", max_ttl_seconds)
            if only_tenants is not None:
                _set_policy_column(conn, project_id, "allowed_tenants", _normalized_entries(only_tenants))
            next_permissions = _next_permissions(permissions, only_permissions, add_allow, remove_allow)
            if next_permissions is not None:
                _set_policy_column(conn, project_id, "allowed_permissions", next_permissions)
            return self._read_updated_policy(conn, project_id)
