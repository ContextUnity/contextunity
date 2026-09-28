"""Project-bound bootstrap and session-token verification for PKI handlers."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload
from contextunity.shield.db.sqlite_access import fetch_one, sql_optional_text
from contextunity.shield.helpers import ShieldResponseFactory, get_str
from grpc.aio import ServicerContext

ContextUnit = contextunit_pb2.ContextUnit
ShieldServicerContext = ServicerContext[ContextUnit, ContextUnit]

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB


def project_id_from_payload(payload: ContextUnitPayload) -> str:
    """Resolve project id from camelCase or snake_case payload keys."""
    return get_str(payload, "projectId") or get_str(payload, "project_id")


def verify_project_bootstrap_token(
    db: ShieldDB,
    respond: ShieldResponseFactory,
    context: ShieldServicerContext,
    project_id: str,
    required_permission: str,
) -> tuple[ContextToken | None, ContextUnit | None]:
    """Verify a project bootstrap HMAC or renewable Shield session token."""
    from contextunity.core.auth_posture import (
        LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        VerifierAuthority,
        resolve_verified_project_binding,
    )
    from contextunity.core.ed25519 import Ed25519Backend
    from contextunity.core.permissions import expand_permissions
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import verify_token_string
    from contextunity.core.tokens import ProjectBound

    token_str = extract_bearer_token(context)
    if not token_str:
        return None, respond({"error": "unauthenticated", "message": "Missing HMAC authorization bootstrap proof"})

    conn = db.open_connection()
    try:
        row = fetch_one(
            conn,
            "SELECT hmac_secret_encrypted FROM project_keys WHERE project_id = ?",
            (project_id,),
        )
    finally:
        conn.close()

    encrypted_hmac = sql_optional_text(row, "hmac_secret_encrypted") if row is not None else None
    if not encrypted_hmac:
        return None, respond({"error": "unauthenticated", "message": "Project has no HMAC secret registered"})
    hmac_secret = db.decrypt_hmac_secret_text(encrypted_hmac)
    if not hmac_secret:
        return None, respond({"error": "unauthenticated", "message": "Project has no HMAC secret registered"})

    token_kid = token_str.split(".", 1)[0]
    if token_kid.startswith(f"{project_id}:") and "hmac" not in token_kid:
        key_info = db.get_public_key(project_id)
        if not key_info:
            return None, respond({"error": "unauthenticated", "message": "Project has no public key registered"})
        public_key_b64, _algorithm, registered_kid = key_info
        if token_kid != registered_kid:
            return None, respond({"error": "unauthenticated", "message": "Session token key id is not active"})
        verifier = Ed25519Backend(public_key_b64=public_key_b64, kid=registered_kid)
        authority = VerifierAuthority.SHIELD_PROJECT
    else:
        verifier = HmacBackend(project_id, hmac_secret)
        authority = VerifierAuthority.PLATFORM_HMAC

    verified_token = verify_token_string(token_str, verifier)
    if not verified_token:
        return None, respond({"error": "unauthenticated", "message": "Invalid project bootstrap or session token"})
    expiration = verified_token.exp_unix
    expired = (
        expiration is not None and (type(expiration) not in (int, float) or not math.isfinite(expiration))
    ) or verified_token.is_expired()
    if expired:
        return None, respond({"error": "unauthenticated", "message": "Bootstrap token has expired"})
    try:
        binding = resolve_verified_project_binding(
            verified_token,
            authority=authority,
            verifier_project_id=project_id,
            allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        )
    except PermissionError:
        return None, respond({"error": "unauthenticated", "message": "Token project binding is invalid"})
    if not isinstance(binding, ProjectBound) or binding.project_id != project_id:
        return None, respond({"error": "permission_denied", "message": "Token is not bound to the requested project"})

    if required_permission not in set(expand_permissions(verified_token.permissions)):
        return None, respond(
            {
                "error": "permission_denied",
                "message": f"Bootstrap token lacks required permission '{required_permission}'",
            }
        )
    if not verified_token.can_access_tenant(project_id):
        return None, respond(
            {"error": "permission_denied", "message": f"Bootstrap token is not scoped for project '{project_id}'"}
        )
    return verified_token, None
