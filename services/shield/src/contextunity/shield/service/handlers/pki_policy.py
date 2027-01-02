"""Project-admin PKI policy, revocation, and key-management handlers."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.core.engram_service_binding import is_finite_timestamp
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.token_utils.identity import is_session_token
from contextunity.shield.db.pki import is_valid_project_id
from contextunity.shield.db.policy import RESERVED_PERMISSION_PREFIXES, PolicyCeilingField
from contextunity.shield.db.sqlite_access import fetch_one, run_blocking, run_exclusive, sql_optional_text
from contextunity.shield.helpers import ShieldResponseFactory, get_int, get_str, payload_str_list, request_payload
from contextunity.shield.service.handlers.pki_bootstrap import (
    ShieldServicerContext,
    project_id_from_payload,
    verify_project_bootstrap_token,
)
from contextunity.shield.token_hash import verify_admin_token_hash

ContextUnit = contextunit_pb2.ContextUnit
_DEFAULT_REVOKE_TTL_SECONDS = 86400
logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.revocation import RevocationStore


def _admin_credential_matches(db: ShieldDB, project_id: str, token_str: str) -> bool:
    conn = db.open_connection()
    try:
        row = fetch_one(conn, "SELECT admin_token_hash FROM project_keys WHERE project_id = ?", (project_id,))
    finally:
        conn.close()
    stored_hash = sql_optional_text(row, "admin_token_hash") if row is not None else None
    return bool(stored_hash) and verify_admin_token_hash(token_str, stored_hash)


def _claimed_project_id(token_str: str) -> str | None:
    """Return the project named by a well-formed ``shield-admin:{project_id}:{secret}`` bearer."""
    parts = token_str.split(":")
    if len(parts) != 3 or parts[0] != "shield-admin" or not is_valid_project_id(parts[1]):
        return None
    # The secret is exactly one non-empty token without whitespace.
    return parts[1] if parts[2].split() == [parts[2]] else None


async def verify_admin_token(
    db: ShieldDB, respond: ShieldResponseFactory, token_str: str
) -> tuple[str, ContextUnit | None]:
    """Verify a project-scoped Shield administrative token.

    A structurally invalid bearer is rejected before any database or PBKDF2
    work. Every failure returns the same reply, so a caller cannot tell an
    unknown project from a bad credential.
    """
    project_id = _claimed_project_id(token_str)
    if project_id is not None and await run_blocking(_admin_credential_matches, db, project_id, token_str):
        return project_id, None
    return "", respond({"error": "unauthenticated", "message": "Invalid project admin credentials"})


def _platform_admin_required(
    respond: ShieldResponseFactory, project_id: str, field: PolicyCeilingField, widened: tuple[str, ...]
) -> ContextUnit:
    logger.warning(
        "SECURITY: denied project-admin policy widening project=%s field=%s entries=%s", project_id, field, widened
    )
    return respond(
        {
            "error": "forbidden",
            "message": (
                f"Project admin token may only preserve or narrow {field}; widening {list(widened)} requires the "
                "platform operator (local `contextshield project-policy` with SHIELD_MASTER_KEY)"
            ),
        }
    )


async def _set_ceiling(
    db: ShieldDB, respond: ShieldResponseFactory, project_id: str, field: PolicyCeilingField, requested: list[str]
) -> ContextUnit:
    outcome = await run_exclusive(db.narrow_policy, project_id, field, requested)
    if isinstance(outcome, tuple):
        return _platform_admin_required(respond, project_id, field, outcome)
    stored = outcome.allowed_permissions if field is PolicyCeilingField.PERMISSIONS else outcome.allowed_tenants
    return respond({"status": "ok", f"allowed_{field}": list(stored)})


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
    project_id, error = await verify_admin_token(db, respond, extract_bearer_token(context))
    if error is not None:
        return error
    payload = request_payload(request)
    if get_str(payload, "project_id") != project_id:
        return respond({"error": "forbidden", "message": "Token scoped to different project"})

    match get_str(payload, "action"):
        case "set_permissions":
            permissions = [entry.strip() for entry in payload_str_list(payload, "permissions") if entry.strip()]
            if any(permission.startswith(RESERVED_PERMISSION_PREFIXES) for permission in permissions):
                return respond(
                    {
                        "error": "forbidden",
                        "message": "Project admin token cannot grant reserved administrative permissions",
                    }
                )
            return await _set_ceiling(db, respond, project_id, PolicyCeilingField.PERMISSIONS, permissions)
        case "set_tenants":
            tenants = payload_str_list(payload, "allowed_tenants")
            return await _set_ceiling(db, respond, project_id, PolicyCeilingField.TENANTS, tenants)
        case "reset_hmac":
            new_secret = await run_exclusive(
                db.reset_hmac, project_id, hmac_secret=get_str(payload, "hmac_secret") or None
            )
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
            policy = await run_blocking(db.get_policy, project_id)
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
    key_info = await run_blocking(db.get_public_key, project_id)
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
    verified_token, error_response = await verify_project_bootstrap_token(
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
        record = await run_exclusive(db.rotate_key, project_id)
    except ValueError as error:
        return respond({"error": "not_found", "message": str(error)})
    return respond(
        {
            "new_public_key_b64": record.public_key_b64,
            "kid": record.kid,
            "rotation_count": record.rotation_count,
        }
    )
