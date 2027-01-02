"""Project-bound bootstrap and session-token verification for PKI handlers."""

from __future__ import annotations

import math
from enum import Enum
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.core.auth_posture import (
    LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
    VerifierAuthority,
    resolve_verified_project_binding,
)
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.permissions import expand_permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.shield.db.sqlite_access import run_blocking
from contextunity.shield.helpers import ShieldResponseFactory, get_str
from grpc.aio import ServicerContext

ContextUnit = contextunit_pb2.ContextUnit
ShieldServicerContext = ServicerContext[ContextUnit, ContextUnit]

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB


def project_id_from_payload(payload: ContextUnitPayload) -> str:
    """Resolve project id from camelCase or snake_case payload keys."""
    return get_str(payload, "projectId") or get_str(payload, "project_id")


class BootstrapKeyKind(Enum):
    """Credential family selected by the key slot of a project key id."""

    HMAC = "hmac"
    ED25519_SESSION = "ed25519_session"


def parse_bootstrap_kid(token_kid: str, project_id: str) -> BootstrapKeyKind | None:
    """Classify a ``{project_id}:{key_slot}`` key id by its key slot.

    Returns:
        ``HMAC`` for the slot ``hmac`` or ``hmac-*``, ``ED25519_SESSION`` for any
        other slot, or ``None`` when the key id is malformed or names another project.
    """
    parts = token_kid.split(":")
    if len(parts) != 2 or parts[0] != project_id or not parts[1]:
        return None
    key_slot = parts[1]
    if key_slot == "hmac" or key_slot.startswith("hmac-"):
        return BootstrapKeyKind.HMAC
    return BootstrapKeyKind.ED25519_SESSION


def _authenticate(db: ShieldDB, project_id: str, token_str: str) -> tuple[ContextToken, VerifierAuthority] | str:
    """Verify the token with the key its key id names; return a denial message on failure."""
    token_kid = token_str.split(".", 1)[0]
    match parse_bootstrap_kid(token_kid, project_id):
        case BootstrapKeyKind.ED25519_SESSION:
            key_info = db.get_public_key(project_id)
            if not key_info:
                return "Project has no public key registered"
            public_key_b64, _algorithm, registered_kid = key_info
            if token_kid != registered_kid:
                return "Session token key id is not active"
            verifier = Ed25519Backend(public_key_b64=public_key_b64, kid=registered_kid)
            authority = VerifierAuthority.SHIELD_PROJECT
        case BootstrapKeyKind.HMAC:
            key_blobs = db.fetch_project_key_blobs(project_id)
            hmac_secret = db.decrypt_hmac_secret_text(key_blobs[1]) if key_blobs else None
            if not hmac_secret:
                return "Project has no HMAC secret registered"
            verifier = HmacBackend(project_id, hmac_secret)
            authority = VerifierAuthority.PLATFORM_HMAC
        case None:
            return "Invalid project bootstrap or session token"

    verified_token = verify_token_string(token_str, verifier)
    if not verified_token:
        return "Invalid project bootstrap or session token"
    return verified_token, authority


async def verify_project_bootstrap_token(
    db: ShieldDB,
    respond: ShieldResponseFactory,
    context: ShieldServicerContext,
    project_id: str,
    required_permission: str,
) -> tuple[ContextToken | None, ContextUnit | None]:
    """Verify a project bootstrap HMAC or renewable Shield session token.

    Key lookup, secret decryption and signature verification run on a worker thread.
    """
    token_str = extract_bearer_token(context)
    if not token_str:
        return None, respond({"error": "unauthenticated", "message": "Missing HMAC authorization bootstrap proof"})

    outcome = await run_blocking(_authenticate, db, project_id, token_str)
    if isinstance(outcome, str):
        return None, respond({"error": "unauthenticated", "message": outcome})
    verified_token, authority = outcome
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
