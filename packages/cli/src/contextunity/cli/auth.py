"""Operator auth — local credentials (core) and Shield session (remote)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime

from contextunity.cli.config import get_cli_config
from contextunity.cli.operator_policy import validate_profile_for_use
from contextunity.core.auth_posture import AuthRuntimePosture, resolve_auth_runtime_posture
from contextunity.core.config import get_core_config, get_env, resolve_credentials_path, resolve_operator_profile
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    TARGET_LOCAL,
    CredentialProfile,
    clear_profile,
    credential_is_expired,
    credential_target,
    is_local_credential_kind,
    list_profiles,
    load_credentials,
    load_profile,
    load_profile_token,
    save_profile,
)
from contextunity.core.permissions import Permissions
from contextunity.core.signing import AuthBackend, HmacBackend, _request_session_token, get_signing_backend
from contextunity.core.token_utils import (
    build_verifier_backend_from_token_string,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken, PlatformBound, TokenBuilder

# Re-export credential store for CLI callers
__all__ = [
    "CredentialProfile",
    "clear_profile",
    "list_profiles",
    "load_credentials",
    "load_profile",
    "load_profile_token",
    "local_platform_signer",
    "resolve_credentials_path",
    "mint_local_operator_token",
    "mint_shield_session_token",
    "now_iso",
    "save_profile",
    "verified_local_platform_token",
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


def verified_local_platform_token(entry: CredentialProfile) -> ContextToken:
    """Return the verified token of one stored local credential.

    The entry must be a local credential kind bound to the local target, be
    unexpired, and hold a bearer that verifies as ``PlatformBound`` under the
    platform HMAC authority.

    Raises:
        ConfigurationError: If the entry is not a local credential, is expired,
            or no verifier is configured.
        SecurityError: If the bearer fails verification or is not ``PlatformBound``.
    """
    if not is_local_credential_kind(entry["kind"]) or credential_target(entry) != TARGET_LOCAL:
        raise ConfigurationError(
            "The stored profile is not a local operator credential; run `contextunity local auth login`.",
            code="CONFIGURATION_ERROR",
        )
    if credential_is_expired(entry):
        raise ConfigurationError(
            "The stored local operator credential is expired; run `contextunity local auth login`.",
            code="CONFIGURATION_ERROR",
        )
    token = verify_stored_token(entry["token"])
    if not isinstance(token.project_binding, PlatformBound):
        raise SecurityError("The stored local operator credential is not platform-bound", code="INVALID_TOKEN")
    return token


def local_platform_signer(profile: str | None, *, brain_url: str) -> tuple[ContextToken, AuthBackend]:
    """Admit local platform signing for one stored profile and return its token and HMAC backend.

    Signing with the ``CU_PLATFORM_SECRET`` root is admitted only when all hold:

    * no ``CU_TOKEN`` override is set — an injected bearer has no stored provenance;
    * ``brain_url`` carries no ``remote:`` prefix;
    * the CLI configuration resolves to the ``local-no-shield`` posture
      (``cli.default_target: local`` and ``shield.enabled: false``);
    * the stored profile is a ``local-platform-admin`` credential that passes
      ``validate_profile_for_use`` for ``brain_url`` (loopback target, matching audience);
    * ``verified_local_platform_token`` accepts the stored bearer.

    Raises:
        ConfigurationError: If any admission condition fails or
            ``CU_PLATFORM_SECRET`` is not configured.
        SecurityError: If the stored bearer fails verification.
    """
    if (get_env("CU_TOKEN") or "").strip():
        raise ConfigurationError(
            "A CU_TOKEN bearer has no local provenance; unset CU_TOKEN and use the stored local profile "
            "(`contextunity local auth login`).",
            code="CONFIGURATION_ERROR",
        )
    if brain_url.strip().startswith("remote:"):
        raise ConfigurationError(
            "A `remote:` target is not the local runtime; local platform signing is refused.",
            code="CONFIGURATION_ERROR",
        )
    config = get_cli_config()
    posture = resolve_auth_runtime_posture(
        local_mode=config.cli.default_target == "local",
        shield_enabled=config.shield.enabled,
    )
    if posture is not AuthRuntimePosture.LOCAL_NO_SHIELD:
        raise ConfigurationError(
            f"Local platform signing requires the local-no-shield posture; this configuration is {posture.value}.",
            code="CONFIGURATION_ERROR",
        )
    entry = load_profile(profile or resolve_operator_profile(default="local"))
    if entry is None:
        raise ConfigurationError(
            "No stored local operator profile; run `contextunity local auth login`.",
            code="CONFIGURATION_ERROR",
        )
    if entry["kind"] != KIND_LOCAL_PLATFORM_ADMIN:
        raise ConfigurationError(
            "Local platform signing requires a local-platform-admin profile; "
            "run `contextunity local auth login` without --tenant.",
            code="CONFIGURATION_ERROR",
        )
    validate_profile_for_use(entry, brain_url=brain_url)
    token = verified_local_platform_token(entry)
    return token, get_signing_backend(project_id="platform")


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
