"""Registration token verification helpers."""

from __future__ import annotations

from contextunity.core import contextunit_pb2
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.exceptions import SecurityError
from contextunity.core.signing import VerifierBackend
from grpc.aio import ServicerContext

ContextUnit = contextunit_pb2.ContextUnit


def extract_registration_token_string(
    context: ServicerContext[ContextUnit, ContextUnit],
) -> str:
    """Extract bearer token from gRPC metadata for registration RPCs."""
    from contextunity.core.grpc_metadata import extract_bearer_token

    return extract_bearer_token(context)


def _is_session_key_version(key_version: str) -> bool:
    """Return whether the ``kid`` key-version part names a Shield session key."""
    return "session" in key_version


async def build_registration_verifier(
    *,
    token_str: str,
    project_id: str,
    shield_enabled: bool,
) -> VerifierBackend:
    """Build a verifier backend for registration/auth bootstrap."""
    parts = token_str.rsplit(".", 2)
    if len(parts) != 3:
        raise SecurityError("Registration token must use composite kid wire format")

    kid = parts[0]
    if ":" not in kid:
        raise SecurityError(
            "Registration token must use composite kid format '<project>:<key-version>'"
        )

    caller_project_id, key_version = kid.split(":", 1)
    if caller_project_id != project_id:
        raise SecurityError(
            f"Registration token project mismatch: token='{caller_project_id}', target='{project_id}'"
        )

    from contextunity.core.auth_posture import resolve_auth_runtime_posture
    from contextunity.core.config import get_core_config

    config = get_core_config()
    posture = resolve_auth_runtime_posture(
        local_mode=config.local_mode,
        shield_enabled=shield_enabled,
    )

    if _is_session_key_version(key_version):
        if not posture.shield_enabled:
            raise SecurityError(
                "Shield session token rejected because this manifest disables Shield"
            )
        from contextunity.router.service.shield_client import get_shield_url

        shield_url = get_shield_url()
        if not shield_url:
            raise SecurityError(
                f"No public key for project '{project_id}' and Shield is not configured."
            )

        from contextunity.core.token_utils import fetch_project_public_key_async

        from contextunity.router.core import get_core_config as get_router_config

        public_key_b64, _returned_kid = await fetch_project_public_key_async(
            project_id,
            kid,
            shield_url,
            provenance="router:register_manifest:fetch_public_key",
            config=get_router_config(),
        )

        try:
            from contextunity.core.ed25519 import Ed25519Backend
        except ImportError as exc:
            raise SecurityError("Ed25519 backend unavailable — missing dependency.") from exc

        return Ed25519Backend(public_key_b64=public_key_b64, kid=kid)

    if posture.shield_enabled:
        raise SecurityError(
            "Project HMAC registration is not admitted when manifest Shield is enabled"
        )

    from contextunity.core.auth_posture import resolve_platform_hmac_secret

    try:
        stored_secret = resolve_platform_hmac_secret(
            posture,
            platform_secret=config.security.platform_secret,
            project_secret=config.security.project_secret,
        )
    except ValueError as exc:
        raise SecurityError(str(exc)) from exc
    if stored_secret:
        from contextunity.core.signing import HmacBackend

        return HmacBackend(project_id, stored_secret)

    raise SecurityError(
        f"No platform HMAC secret available for project '{project_id}'. "
        + "Set CU_PLATFORM_SECRET or enable Shield and use a session token."
    )


async def get_verified_registration_auth_context(
    context: ServicerContext[ContextUnit, ContextUnit],
    *,
    project_id: str,
    shield_enabled: bool,
) -> VerifiedAuthContext:
    """Verify registration token and return canonical auth context."""
    from contextunity.core.token_utils import verify_token_string

    token_str = extract_registration_token_string(context)
    if not token_str:
        raise SecurityError("Missing registration token in gRPC metadata")

    backend = await build_registration_verifier(
        token_str=token_str,
        project_id=project_id,
        shield_enabled=shield_enabled,
    )
    token = verify_token_string(token_str, backend)
    if token is None:
        raise SecurityError("Registration token cryptographic verification failed")
    if token.is_expired():
        raise SecurityError(f"Registration token expired for project '{project_id}'.")

    from contextunity.core.auth_posture import (
        LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        VerifierAuthority,
        resolve_verified_project_binding,
    )
    from contextunity.core.tokens import ProjectBound

    try:
        binding = resolve_verified_project_binding(
            token,
            authority=(
                VerifierAuthority.SHIELD_PROJECT
                if _is_session_key_version(token_str.rsplit(".", 2)[0].partition(":")[2])
                else VerifierAuthority.PLATFORM_HMAC
            ),
            verifier_project_id=project_id,
            allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        )
    except PermissionError as exc:
        raise SecurityError("Registration token project binding is invalid") from exc
    if not isinstance(binding, ProjectBound) or binding.project_id != project_id:
        raise SecurityError("Registration requires an exact signed ProjectBound token")

    from contextunity.core.security.backend_resolver import is_token_revoked

    if await is_token_revoked(token, service_name="Router RegisterManifest"):
        raise SecurityError("Registration token is revoked or revocation state is unavailable")
    return VerifiedAuthContext.from_token(token, token_str, project_binding=binding)
