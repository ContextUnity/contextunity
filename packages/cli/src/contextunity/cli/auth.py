"""Operator auth — local credentials (core) and Shield session (remote)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime

from contextunity.cli.config import get_cli_config
from contextunity.cli.operator_policy import OperatorDestination, validate_profile_for_use
from contextunity.core.auth_posture import AuthRuntimePosture, resolve_auth_runtime_posture
from contextunity.core.config import get_core_config, get_env, resolve_credentials_path, resolve_operator_profile
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    TARGET_LOCAL,
    CredentialProfile,
    brain_url_is_local,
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
    serialize_token,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound, TokenBuilder

# Re-export credential store for CLI callers
__all__ = [
    "LOCAL_EXECUTION_TOKEN_TTL_S",
    "CredentialProfile",
    "clear_profile",
    "list_profiles",
    "load_credentials",
    "load_profile",
    "load_profile_token",
    "local_execution_signer",
    "local_platform_signer",
    "resolve_credentials_path",
    "mint_local_execution_bearer",
    "mint_local_operator_token",
    "mint_shield_session_token",
    "now_iso",
    "save_profile",
    "verified_local_platform_token",
    "verify_stored_token",
    "_now_iso",
]

mint_local_admin_token = mint_local_operator_token

LOCAL_EXECUTION_TOKEN_TTL_S = 300.0
_LOCAL_EXECUTION_PERMISSIONS: tuple[str, ...] = (
    Permissions.ROUTER_EXECUTE,
    Permissions.TRACE_WRITE,
    Permissions.PRIVACY_ANONYMIZE,
    Permissions.PRIVACY_DEANONYMIZE,
    Permissions.PRIVACY_CHECK_PII,
)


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


def _admitted_local_platform_token(
    profile: str | None, *, brain_url: str, router_url: str | None = None
) -> ContextToken:
    """Admit local platform signing for one stored profile and return its verified token.

    Signing with the platform HMAC root is admitted only when all hold:

    * no ``CU_TOKEN`` override is set — an injected bearer has no stored provenance;
    * neither ``brain_url`` nor ``router_url`` carries a ``remote:`` prefix;
    * ``router_url``, when given, is a loopback endpoint;
    * the CLI configuration resolves to the ``local-no-shield`` posture
      (``cli.default_target: local`` and ``shield.enabled: false``);
    * the stored profile is a ``local-platform-admin`` credential that passes
      ``validate_profile_for_use`` for ``brain_url`` (loopback target, matching audience);
    * ``verified_local_platform_token`` accepts the stored bearer.

    Raises:
        ConfigurationError: If any admission condition fails.
        SecurityError: If the stored bearer fails verification.
    """
    if (get_env("CU_TOKEN") or "").strip():
        raise ConfigurationError(
            "A CU_TOKEN bearer has no local provenance; unset CU_TOKEN and use the stored local profile "
            "(`contextunity local auth login`).",
            code="CONFIGURATION_ERROR",
        )
    if any(target.strip().startswith("remote:") for target in (brain_url, router_url or "")):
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
    validate_profile_for_use(
        entry,
        destination=OperatorDestination.BRAIN,
        endpoint=brain_url,
        from_dotenv=False,
    )
    if router_url is not None and not brain_url_is_local(router_url):
        raise ConfigurationError(
            "Local platform signing requires a loopback Router target.",
            code="CONFIGURATION_ERROR",
        )
    return verified_local_platform_token(entry)


def local_platform_signer(profile: str | None, *, brain_url: str) -> tuple[ContextToken, AuthBackend]:
    """Admit local platform signing for ``brain_url`` and return the token and the process signing backend.

    Applies ``_admitted_local_platform_token`` and installs the platform HMAC
    backend that ``get_signing_backend`` resolves as the process signing backend.

    Raises:
        ConfigurationError: If any admission condition fails or no platform HMAC
            root is configured.
        SecurityError: If the stored bearer fails verification.
    """
    token = _admitted_local_platform_token(profile, brain_url=brain_url)
    return token, get_signing_backend(project_id="platform")


def local_execution_signer(profile: str | None, *, brain_url: str, router_url: str) -> tuple[ContextToken, HmacBackend]:
    """Admit local graph execution and return the operator token with an isolated platform HMAC backend.

    Applies ``_admitted_local_platform_token`` for ``brain_url`` and the loopback
    ``router_url``, and requires ``CU_PLATFORM_SECRET`` itself. The returned
    backend is built from that secret and leaves the process signing backend
    untouched.

    Raises:
        ConfigurationError: If any admission condition fails or
            ``CU_PLATFORM_SECRET`` is not configured.
        SecurityError: If the stored bearer fails verification.
    """
    token = _admitted_local_platform_token(profile, brain_url=brain_url, router_url=router_url)
    platform_secret = get_core_config().security.platform_secret.strip()
    if not platform_secret:
        raise ConfigurationError(
            "Local graph execution requires CU_PLATFORM_SECRET.",
            code="CONFIGURATION_ERROR",
        )
    return token, HmacBackend("platform", platform_secret)


def mint_local_execution_bearer(
    operator_token: ContextToken,
    platform_backend: HmacBackend,
    *,
    project_id: str,
    tenant_id: str,
) -> str:
    """Mint the in-memory Router execution bearer for one local graph run.

    ``operator_token`` and ``platform_backend`` are the pair that
    ``local_execution_signer`` admitted. The bearer is a root token carrying
    ``ProjectBound(project_id)``, ``allowed_tenants=(tenant_id,)``, and the stored
    operator's ``agent_id`` as ``user_id``. Its permissions are the ones Router
    takes from the caller token on every graph run: ``router:execute`` admits
    ``ExecuteAgent`` and ``StreamAgent`` at the interceptor, ``trace:write``
    persists the terminal Execution Trace to Brain, and ``privacy:anonymize``,
    ``privacy:deanonymize`` and ``privacy:check_pii`` are the scopes each node
    with PII masking attenuates to. It expires after
    ``LOCAL_EXECUTION_TOKEN_TTL_S`` or at the operator token's expiry, whichever
    comes first. It is signed with the platform HMAC root under the
    ``<project_id>:hmac-001`` key id, which the local no-Shield Router verifier
    binds to the same project.
    """
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=_LOCAL_EXECUTION_PERMISSIONS,
        project_binding=ProjectBound(project_id),
        allowed_tenants=(tenant_id,),
        ttl_s=LOCAL_EXECUTION_TOKEN_TTL_S,
        user_id=operator_token.agent_id,
        agent_id="cli:operator",
    )
    capped = replace(token, exp_unix=min(token.exp_unix or 0.0, operator_token.exp_unix or 0.0))
    return serialize_token(capped, backend=HmacBackend(project_id, platform_backend.secret))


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
