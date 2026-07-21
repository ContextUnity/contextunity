"""Operator auth — local credentials (core) and Shield session (remote)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime

from contextunity.core.config import get_core_config, resolve_credentials_path
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    CredentialProfile,
    clear_profile,
    list_profiles,
    load_credentials,
    load_profile,
    load_profile_token,
    save_profile,
)
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend, _request_session_token
from contextunity.core.token_utils import (
    build_verifier_backend_from_token_string,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken, TokenBuilder

# Re-export credential store for CLI callers
__all__ = [
    "CredentialProfile",
    "clear_profile",
    "list_profiles",
    "load_credentials",
    "load_profile",
    "load_profile_token",
    "resolve_credentials_path",
    "mint_local_operator_token",
    "mint_shield_session_token",
    "now_iso",
    "save_profile",
    "verify_stored_token",
    "_now_iso",
]

mint_local_admin_token = mint_local_operator_token


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


now_iso = _now_iso


def verify_stored_token(token_str: str) -> ContextToken:
    config = get_core_config()
    backend = build_verifier_backend_from_token_string(
        token_str,
        shield_url=config.shield_url,
        service_name="CLI",
        config=config,
    )
    if backend is None:
        raise ConfigurationError(
            "Cannot verify operator token — configure CU_PLATFORM_SECRET or Shield URL.",
            code="CONFIGURATION_ERROR",
        )
    token = verify_token_string(token_str.strip(), backend)
    if token is None:
        raise SecurityError("Stored operator token failed verification", code="INVALID_TOKEN")
    kid = token_str.strip().removeprefix("Bearer ").rsplit(".", 2)[0]
    verifier_project_id, _, key_version = kid.partition(":")
    from contextunity.core.auth_posture import (
        LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        VerifierAuthority,
        resolve_verified_project_binding,
    )

    authority = VerifierAuthority.SHIELD_PROJECT if "session" in key_version else VerifierAuthority.PLATFORM_HMAC
    try:
        binding = resolve_verified_project_binding(
            token,
            authority=authority,
            verifier_project_id=verifier_project_id,
            allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        )
    except PermissionError as exc:
        raise SecurityError(str(exc), code="INVALID_TOKEN") from exc
    return replace(token, project_binding=binding)


async def mint_shield_session_token(
    *,
    project_id: str,
    project_secret: str,
    shield_url: str,
) -> tuple[str, float]:
    """Stage B — Shield IssueSessionToken with admin:read attenuation."""
    secret = project_secret.strip()
    if not secret:
        raise ConfigurationError(
            "CU_PROJECT_SECRET is required for Shield session login",
            code="CONFIGURATION_ERROR",
        )
    if not shield_url.strip():
        raise ConfigurationError(
            "shield_url / CU_SHIELD_GRPC_URL is required for Shield session login",
            code="CONFIGURATION_ERROR",
        )

    hmac_backend = HmacBackend(project_id, secret)
    requested = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.ADMIN_READ,),
        ttl_s=3600.0,
        agent_id="cli:operator",
        user_id="cli-operator",
    )

    def _call() -> tuple[str, str, float]:
        return _request_session_token(
            project_id,
            shield_url.strip(),
            hmac_backend,
            requested_token=requested,
        )

    session_token, _kid, expires_at = await asyncio.to_thread(_call)
    if not session_token:
        raise SecurityError("Shield returned an empty session token", code="SHIELD_INVALID_RESPONSE")
    return session_token, expires_at
