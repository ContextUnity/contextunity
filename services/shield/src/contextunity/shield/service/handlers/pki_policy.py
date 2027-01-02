"""Project-admin PKI policy, revocation, and key-management handlers."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.token_utils.identity import is_session_token
from contextunity.shield.db.pki import is_valid_project_id
from contextunity.shield.db.policy import PolicyCeilingField
from contextunity.shield.db.sqlite_access import fetch_one, run_blocking, run_exclusive, sql_optional_text
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldUnauthenticatedError, ShieldValidationError
from contextunity.shield.helpers import (
    ShieldResponseFactory,
    get_positive_int,
    get_str,
    get_supplied_str,
    payload_str_list,
    request_payload,
)
from contextunity.shield.service.handlers.pki_bootstrap import (
    ShieldServicerContext,
    denial,
    project_id_from_payload,
    require_live_session,
    revocation_state,
    verify_project_bootstrap_token,
)
from contextunity.shield.token_hash import verify_admin_token_hash

ContextUnit = contextunit_pb2.ContextUnit
_DEFAULT_REVOKE_TTL_SECONDS = 86400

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


async def verify_admin_token(db: ShieldDB, token_str: str) -> str:
    """Return the project of a valid project-scoped Shield administrative token.

    A structurally invalid bearer is rejected before any database or PBKDF2
    work.

    Raises:
        ShieldUnauthenticatedError: With one message for every failure, so a caller
            cannot tell an unknown project from a bad credential.
    """
    project_id = _claimed_project_id(token_str)
    if project_id is None or not await run_blocking(_admin_credential_matches, db, project_id, token_str):
        raise ShieldUnauthenticatedError("Invalid project admin credentials")
    return project_id


async def _set_ceiling(
    db: ShieldDB, respond: ShieldResponseFactory, project_id: str, field: PolicyCeilingField, requested: list[str]
) -> ContextUnit:
    outcome = await run_exclusive(db.narrow_policy, project_id, field, requested)
    if isinstance(outcome, tuple):
        raise denial(
            project_id,
            f"Project admin token may only preserve or narrow {field}; widening {list(outcome)} requires the "
            "platform operator (local `contextshield project-policy` with SHIELD_MASTER_KEY)",
        )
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
    sets (the project's own tenant is always allowed) and deny any added entry.
    Widening is reserved to the platform operator's local CLI, which writes the
    Shield database directly.
    """
    project_id = await verify_admin_token(db, extract_bearer_token(context))
    payload = request_payload(request)
    requested_project_id = get_str(payload, "project_id")
    if not requested_project_id:
        raise ShieldValidationError("Missing 'project_id'")
    if requested_project_id != project_id:
        raise denial(project_id, "Token scoped to different project")

    match get_str(payload, "action"):
        case "set_permissions":
            permissions = payload_str_list(payload, "permissions")
            return await _set_ceiling(db, respond, project_id, PolicyCeilingField.PERMISSIONS, permissions)
        case "set_tenants":
            tenants = payload_str_list(payload, "allowed_tenants")
            return await _set_ceiling(db, respond, project_id, PolicyCeilingField.TENANTS, tenants)
        case "reset_hmac":
            supplied = get_supplied_str(payload, "hmac_secret")
            new_secret = await run_exclusive(db.reset_hmac, project_id, hmac_secret=supplied)
            return respond({"status": "ok", "new_hmac_secret": new_secret})
        case "revoke_token":
            revocation_id = get_str(payload, "revocation_id")
            if not revocation_id:
                raise ShieldValidationError("Missing 'revocation_id'")
            if not revocation_id.startswith(f"session:{project_id}:"):
                raise denial(project_id, "revocation_id does not belong to this project")
            ttl_seconds = get_positive_int(payload, "ttl_seconds") or _DEFAULT_REVOKE_TTL_SECONDS
            with revocation_state(project_id):
                await get_revocation_store().revoke(
                    revocation_id, ttl=ttl_seconds, reason=f"admin revoke ({project_id})"
                )
            return respond({"status": "ok", "revoked": revocation_id})
        case "revoke_all":
            with revocation_state(project_id):
                epoch = await get_revocation_store().bump_project_epoch(project_id)
            return respond({"status": "ok", "epoch": epoch})
        case "view_policy":
            policy = await run_blocking(db.get_policy, project_id)
            if not policy:
                raise ShieldNotFoundError(f"No policy for '{project_id}'")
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
            raise ShieldValidationError("Unknown SyncProjectPolicy action")


async def get_project_public_key(db: ShieldDB, respond: ShieldResponseFactory, request: ContextUnit) -> ContextUnit:
    """Return a project's Ed25519 public key for verification."""
    project_id = project_id_from_payload(request_payload(request))
    if not project_id:
        raise ShieldValidationError("Missing 'project_id'")
    key_info = await run_blocking(db.get_public_key, project_id)
    if not key_info:
        raise ShieldNotFoundError(f"Project '{project_id}' not found")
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
        raise ShieldValidationError("Missing 'project_id'")
    token = await verify_project_bootstrap_token(db, context, project_id, Permissions.SHIELD_PROJECT_KEY_ROTATE)
    if is_session_token(token.token_id, token.token_kind):
        if not token.revocation_id:
            raise ShieldUnauthenticatedError("Session token has no revocation identifier")
        await require_live_session(get_revocation_store, token, project_id)
    record = await run_exclusive(db.rotate_key, project_id)
    return respond(
        {
            "new_public_key_b64": record.public_key_b64,
            "kid": record.kid,
            "rotation_count": record.rotation_count,
        }
    )
