"""Project-admin PKI policy, revocation, and key-management handlers."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.core.engram_service_binding import is_finite_timestamp
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.token_utils.identity import is_session_token
from contextunity.shield.db.sqlite_access import fetch_one, sql_optional_text
from contextunity.shield.helpers import ShieldResponseFactory, get_int, get_str, payload_str_list, request_payload
from contextunity.shield.service.handlers.pki_bootstrap import (
    ShieldServicerContext,
    project_id_from_payload,
    verify_project_bootstrap_token,
)

ContextUnit = contextunit_pb2.ContextUnit
_DEFAULT_REVOKE_TTL_SECONDS = 86400
logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.revocation import RevocationStore


def verify_admin_token(db: ShieldDB, respond: ShieldResponseFactory, token_str: str) -> tuple[str, ContextUnit | None]:
    """Verify a project-scoped Shield administrative token."""
    from contextunity.shield.token_hash import verify_admin_token_hash

    if not token_str or not token_str.startswith("shield-admin:"):
        return "", respond({"error": "unauthenticated"})
    parts = token_str.split(":", 2)
    if len(parts) != 3:
        return "", respond({"error": "invalid_token_format"})
    project_id = parts[1]
    conn = db.open_connection()
    try:
        row = fetch_one(conn, "SELECT admin_token_hash FROM project_keys WHERE project_id = ?", (project_id,))
    finally:
        conn.close()
    stored_hash = sql_optional_text(row, "admin_token_hash") if row is not None else None
    if not stored_hash:
        return "", respond({"error": "no_admin_token"})
    if not verify_admin_token_hash(token_str, stored_hash):
        return "", respond({"error": "invalid_admin_token"})
    return project_id, None


def _widening_entries(requested: list[str], ceiling: Iterable[str]) -> list[str]:
    return sorted(set(requested).difference(ceiling))


def _platform_admin_required(
    respond: ShieldResponseFactory, project_id: str, field: str, widened: list[str]
) -> ContextUnit:
    logger.warning(
        "SECURITY: denied project-admin policy widening project=%s field=%s entries=%s", project_id, field, widened
    )
    return respond(
        {
            "error": "forbidden",
            "message": (
                f"Project admin token may only preserve or narrow {field}; widening {widened} requires the "
                "platform operator (local `contextshield project-policy` with SHIELD_MASTER_KEY)"
            ),
        }
    )


async def sync_project_policy(
    db: ShieldDB,
    respond: ShieldResponseFactory,
    get_revocation_store: Callable[[], RevocationStore],
    request: ContextUnit,
    context: ShieldServicerContext,
) -> ContextUnit:
    """Apply a project-admin policy or revocation operation.

    A ``shield-admin:{project}`` token is attenuation-only for policy ceilings:
    ``set_permissions`` and ``set_tenants`` may preserve or narrow the stored
    sets (the project's own tenant is always allowed) and return ``forbidden``
    for any added entry. Widening is reserved to the platform operator's local
    CLI, which writes the Shield database directly.
    """
    project_id, error = verify_admin_token(db, respond, extract_bearer_token(context))
    if error is not None:
        return error
    payload = request_payload(request)
    if get_str(payload, "project_id") != project_id:
        return respond({"error": "forbidden", "message": "Token scoped to different project"})

    match get_str(payload, "action"):
        case "set_permissions":
            permissions = [entry.strip() for entry in payload_str_list(payload, "permissions") if entry.strip()]
            if any(
                permission.startswith("admin:")
                or permission.startswith("shield:policy:")
                or permission.startswith("shield:project_key:")
                for permission in permissions
            ):
                return respond(
                    {
                        "error": "forbidden",
                        "message": "Project admin token cannot grant reserved administrative permissions",
                    }
                )
            current = db.get_policy(project_id)
            ceiling: tuple[str, ...] = current.allowed_permissions if current else ()
            if widened := _widening_entries(permissions, ceiling):
                return _platform_admin_required(respond, project_id, "permissions", widened)
            policy = db.update_policy(project_id, only_permissions=permissions)
            return respond({"status": "ok", "allowed_permissions": list(policy.allowed_permissions)})
        case "set_tenants":
            tenants = [entry.strip() for entry in payload_str_list(payload, "allowed_tenants") if entry.strip()]
            current = db.get_policy(project_id)
            # The project's own tenant is always grantable (see IssueSessionToken).
            ceiling = (*(current.allowed_tenants if current else ()), project_id)
            if widened := _widening_entries(tenants, ceiling):
                return _platform_admin_required(respond, project_id, "tenants", widened)
            policy = db.update_policy(project_id, only_tenants=tenants)
            return respond({"status": "ok", "allowed_tenants": list(policy.allowed_tenants)})
        case "reset_hmac":
            new_secret = db.reset_hmac(project_id, hmac_secret=get_str(payload, "hmac_secret") or None)
            return respond({"status": "ok", "new_hmac_secret": new_secret})
        case "revoke_token":
            revocation_id = get_str(payload, "revocation_id")
            if not revocation_id:
                return respond({"error": "validation", "message": "Missing 'revocation_id'"})
            if not revocation_id.startswith(f"session:{project_id}:"):
                return respond({"error": "forbidden", "message": "revocation_id does not belong to this project"})
            ttl_seconds = get_int(payload, "ttl_seconds", _DEFAULT_REVOKE_TTL_SECONDS)
            if ttl_seconds <= 0:
                return respond({"error": "validation", "message": "ttl_seconds must be a positive integer"})
            await get_revocation_store().revoke(revocation_id, ttl=ttl_seconds, reason=f"admin revoke ({project_id})")
            return respond({"status": "ok", "revoked": revocation_id})
        case "revoke_all":
            epoch = await get_revocation_store().bump_project_epoch(project_id)
            return respond({"status": "ok", "epoch": epoch})
        case "view_policy":
            policy = db.get_policy(project_id)
            if not policy:
                return respond({"error": "not_found", "message": f"No policy for '{project_id}'"})
            return respond(
                {
                    "project_id": policy.project_id,
                    "max_ttl_seconds": policy.max_ttl_seconds,
                    "allowed_permissions": list(policy.allowed_permissions),
                    "allowed_tenants": list(policy.allowed_tenants),
                    "created_at": policy.created_at,
                    "updated_at": policy.updated_at,
                }
            )
        case _:
            return respond({"error": "unknown_action"})


async def get_project_public_key(db: ShieldDB, respond: ShieldResponseFactory, request: ContextUnit) -> ContextUnit:
    """Return a project's Ed25519 public key for verification."""
    project_id = project_id_from_payload(request_payload(request))
    if not project_id:
        return respond({"error": "validation", "message": "Missing 'project_id'"})
    key_info = db.get_public_key(project_id)
    if not key_info:
        return respond({"error": "not_found", "message": f"Project '{project_id}' not found"})
    public_key_b64, algorithm, kid = key_info
    return respond({"public_key_b64": public_key_b64, "algorithm": algorithm, "kid": kid})


async def rotate_project_key(
    db: ShieldDB,
    respond: ShieldResponseFactory,
    get_revocation_store: Callable[[], RevocationStore],
    request: ContextUnit,
    context: ShieldServicerContext,
) -> ContextUnit:
    """Rotate a project's Ed25519 keypair after project-bound authorization."""
    from contextunity.core.permissions import Permissions

    project_id = project_id_from_payload(request_payload(request))
    if not project_id:
        return respond({"error": "validation", "message": "Missing 'project_id'"})
    verified_token, error_response = verify_project_bootstrap_token(
        db, respond, context, project_id, Permissions.SHIELD_PROJECT_KEY_ROTATE
    )
    if error_response is not None:
        return error_response
    assert verified_token is not None
    if is_session_token(verified_token.token_id, verified_token.token_kind):
        if not verified_token.revocation_id:
            return respond({"error": "unauthenticated", "message": "Session token has no revocation identifier"})
        if verified_token.iat is not None and not is_finite_timestamp(verified_token.iat):
            return respond({"error": "unauthenticated", "message": "Session token has a malformed issue time"})
        try:
            revocations = get_revocation_store()
            if await revocations.is_revoked(verified_token.revocation_id):
                return respond({"error": "unauthenticated", "message": "Session token is revoked"})
            epoch = await revocations.get_project_epoch(project_id)
            if epoch is not None and (not is_finite_timestamp(verified_token.iat) or verified_token.iat < epoch):
                return respond({"error": "unauthenticated", "message": "Session token predates project epoch"})
        except Exception:
            logger.exception("Key rotation revocation check failed for project %s", project_id)
            return respond({"error": "unavailable", "message": "Session revocation state is unavailable"})
    try:
        record = db.rotate_key(project_id)
    except ValueError as error:
        return respond({"error": "not_found", "message": str(error)})
    return respond(
        {
            "new_public_key_b64": record.public_key_b64,
            "kid": record.kid,
            "rotation_count": record.rotation_count,
        }
    )
