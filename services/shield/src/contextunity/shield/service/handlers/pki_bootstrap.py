"""Project-bound bootstrap and session-token verification for PKI handlers."""

from __future__ import annotations

import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from enum import Enum
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.auth_posture import (
    LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
    VerifierAuthority,
    resolve_verified_project_binding,
)
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.permissions import expand_permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.shield.db.sqlite_access import run_blocking
from contextunity.shield.exceptions import ShieldUnauthenticatedError, ShieldUnavailableError
from contextunity.shield.helpers import get_str
from grpc.aio import ServicerContext

ContextUnit = contextunit_pb2.ContextUnit
ShieldServicerContext = ServicerContext[ContextUnit, ContextUnit]
logger = get_contextunit_logger(__name__)

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.revocation import RevocationStore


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


def denial(project_id: str, reason: str) -> SecurityError:
    """Log why an authenticated caller is denied and build the error to raise.

    The client receives only PERMISSION_DENIED; the reason stays in Shield's log.
    """
    logger.warning("SECURITY: denied project=%s: %s", project_id, reason)
    return SecurityError(reason)


@contextmanager
def revocation_state(project_id: str) -> Generator[None]:
    """Report a revocation-store failure inside the block as UNAVAILABLE."""
    try:
        yield
    except ShieldUnauthenticatedError:
        raise
    except Exception:
        logger.exception("Session revocation state access failed for project %s", project_id)
        raise ShieldUnavailableError("Session revocation state is unavailable") from None


async def require_live_session(
    get_revocation_store: Callable[[], RevocationStore], token: ContextToken, project_id: str
) -> None:
    """Reject a session token that is revoked or was not issued after the project epoch.

    Core token verification has already rejected a malformed expiry or issue time.
    A confirmed revocation is final: the stored reason is read only for the log.

    Raises:
        ShieldUnauthenticatedError: If the session is no longer valid.
        ShieldUnavailableError: If the revocation store cannot be read.
    """
    with revocation_state(project_id):
        revocations = get_revocation_store()
        revocation_id = token.revocation_id
        if not revocation_id or not await revocations.is_revoked(revocation_id):
            epoch = await revocations.get_project_epoch(project_id)
            if epoch is not None and (token.iat is None or token.iat < epoch):
                raise ShieldUnauthenticatedError("Session token predates project epoch")
            return

    try:
        reason = await revocations.get_reason(revocation_id)
    except Exception:
        logger.warning(
            "SECURITY: refused revoked session of project=%s (revocation reason unavailable)", project_id, exc_info=True
        )
        raise ShieldUnauthenticatedError("Session token is revoked") from None
    logger.warning("SECURITY: refused revoked session of project=%s: %s", project_id, reason)
    raise ShieldUnauthenticatedError("Session token is revoked")


def _authenticate(db: ShieldDB, project_id: str, token_str: str) -> tuple[ContextToken, VerifierAuthority]:
    """Verify the token with the key its key id names."""
    token_kid = token_str.split(".", 1)[0]
    match parse_bootstrap_kid(token_kid, project_id):
        case BootstrapKeyKind.ED25519_SESSION:
            key_info = db.get_public_key(project_id)
            if not key_info:
                raise ShieldUnauthenticatedError("Project has no public key registered")
            public_key_b64, _algorithm, registered_kid = key_info
            if token_kid != registered_kid:
                raise ShieldUnauthenticatedError("Session token key id is not active")
            verifier = Ed25519Backend(public_key_b64=public_key_b64, kid=registered_kid)
            authority = VerifierAuthority.SHIELD_PROJECT
        case BootstrapKeyKind.HMAC:
            key_blobs = db.fetch_project_key_blobs(project_id)
            hmac_secret = db.decrypt_hmac_secret_text(key_blobs[1]) if key_blobs else None
            if not hmac_secret:
                raise ShieldUnauthenticatedError("Project has no HMAC secret registered")
            verifier = HmacBackend(project_id, hmac_secret)
            authority = VerifierAuthority.PLATFORM_HMAC
        case None:
            raise ShieldUnauthenticatedError("Invalid project bootstrap or session token")

    verified_token = verify_token_string(token_str, verifier)
    if not verified_token:
        raise ShieldUnauthenticatedError("Invalid project bootstrap or session token")
    return verified_token, authority


async def verify_project_bootstrap_token(
    db: ShieldDB,
    context: ShieldServicerContext,
    project_id: str,
    required_permission: str,
) -> ContextToken:
    """Verify a project bootstrap HMAC or renewable Shield session token.

    Key lookup, secret decryption and signature verification run on a worker thread.

    Raises:
        ShieldUnauthenticatedError: If the bearer is missing, invalid, expired, or bound to another project.
        SecurityError: If the verified token is platform-bound or lacks the permission or the project's tenant.
    """
    token_str = extract_bearer_token(context)
    if not token_str:
        raise ShieldUnauthenticatedError("Missing HMAC authorization bootstrap proof")

    verified_token, authority = await run_blocking(_authenticate, db, project_id, token_str)
    # The token can expire between verification on the worker thread and this point.
    if verified_token.is_expired(now=time.time()):
        raise ShieldUnauthenticatedError("Bootstrap token has expired")
    try:
        binding = resolve_verified_project_binding(
            verified_token,
            authority=authority,
            verifier_project_id=project_id,
            allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        )
    except PermissionError as exc:
        raise ShieldUnauthenticatedError("Token project binding is invalid") from exc
    # Core accepts a platform-bound token for a project that is named "platform".
    if not isinstance(binding, ProjectBound):
        raise denial(project_id, "Token is not bound to the requested project")

    if required_permission not in set(expand_permissions(verified_token.permissions)):
        raise denial(project_id, f"Bootstrap token lacks required permission '{required_permission}'")
    if not verified_token.can_access_tenant(project_id):
        raise denial(project_id, f"Bootstrap token is not scoped for project '{project_id}'")
    return verified_token
