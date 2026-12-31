"""Closed authentication posture and post-verification binding resolution."""

from __future__ import annotations

import warnings
from enum import StrEnum
from typing import Final

from .engram_service_binding import is_finite_timestamp
from .token_utils.identity import TokenKind, is_session_token, parse_legacy_session_project_id
from .tokens import ContextToken, ProjectBinding, ProjectBound

# One code-owned compatibility window for previously issued project tokens.
# The resolver below still requires a non-platform verified key owner and can
# normalize only to that exact ProjectBound value. This gate never upgrades a
# missing binding to PlatformBound and is intentionally not operator-configurable.
LEGACY_PROJECT_BINDING_MIGRATION_ENABLED: Final = True


class AuthRuntimePosture(StrEnum):
    """Resolved deployment and Shield posture."""

    LOCAL_NO_SHIELD = "local-no-shield"
    LOCAL_SHIELD = "local-shield"
    PRODUCTION_NO_SHIELD = "production-no-shield"
    PRODUCTION_SHIELD = "production-shield"

    @property
    def is_local(self) -> bool:
        return self in {self.LOCAL_NO_SHIELD, self.LOCAL_SHIELD}

    @property
    def shield_enabled(self) -> bool:
        return self in {self.LOCAL_SHIELD, self.PRODUCTION_SHIELD}


class VerifierAuthority(StrEnum):
    """Trusted authority that completed cryptographic verification."""

    PLATFORM_HMAC = "platform-hmac"
    SHIELD_PROJECT = "shield-project"


def resolve_auth_runtime_posture(
    *,
    local_mode: bool,
    shield_enabled: bool,
) -> AuthRuntimePosture:
    """Resolve the closed Local/Production x Shield matrix from trusted config."""
    if local_mode:
        return AuthRuntimePosture.LOCAL_SHIELD if shield_enabled else AuthRuntimePosture.LOCAL_NO_SHIELD
    return AuthRuntimePosture.PRODUCTION_SHIELD if shield_enabled else AuthRuntimePosture.PRODUCTION_NO_SHIELD


def resolve_platform_hmac_secret(
    posture: AuthRuntimePosture,
    *,
    platform_secret: str,
    project_secret: str,
) -> str:
    """Resolve the shared HMAC root with the bounded no-Shield legacy alias."""
    canonical = platform_secret.strip()
    legacy = project_secret.strip()

    if posture.shield_enabled:
        return canonical
    if canonical and legacy and canonical != legacy:
        raise ValueError("CU_PLATFORM_SECRET and CU_PROJECT_SECRET contain conflicting values in a no-Shield posture")
    if canonical:
        return canonical
    if legacy:
        warnings.warn(
            "CU_PROJECT_SECRET as a no-Shield HMAC root is deprecated; set CU_PLATFORM_SECRET",
            DeprecationWarning,
            stacklevel=2,
        )
        return legacy
    return ""


def _require_kind_for_authority(token: ContextToken, authority: VerifierAuthority, verifier_project: str) -> None:
    """Fail closed unless the signed token kind belongs to the verifying key family.

    Shield project keys sign session tokens only; platform HMAC never does. A
    signed session kind carries ``ProjectBound``, a finite ``iat``, a finite
    ``exp_unix`` and a non-blank ``revocation_id``. A kind-less Shield token
    passes only as this project's legacy session ID.
    """
    if authority is VerifierAuthority.PLATFORM_HMAC:
        if token.token_kind is TokenKind.SESSION:
            raise PermissionError("Session token was not signed by a Shield project key")
        return
    if token.token_kind is TokenKind.SESSION and not (
        isinstance(token.project_binding, ProjectBound) and is_finite_timestamp(token.iat)
    ):
        raise PermissionError("Session token lacks a signed project binding or finite issue time")
    if token.token_kind is TokenKind.SESSION and not (
        is_finite_timestamp(token.exp_unix)
        and isinstance(token.revocation_id, str)
        and token.revocation_id.strip()
    ):
        raise PermissionError("Session token lacks a finite signed expiry or revocation identifier")
    if is_session_token(token.token_id, token.token_kind) and (
        token.token_kind is TokenKind.SESSION or parse_legacy_session_project_id(token.token_id) == verifier_project
    ):
        return
    raise PermissionError("Shield project keys verify session tokens only")


def resolve_verified_project_binding(
    token: ContextToken,
    *,
    authority: VerifierAuthority,
    verifier_project_id: str,
    allow_legacy_project: bool,
) -> ProjectBinding:
    """Resolve semantic binding only after the caller verified the signature.

    ``verifier_project_id`` is the bounded key-owner candidate selected from
    ``kid``. It is compared with the signed claim here; it never becomes
    platform authority merely because the signed claim is absent. The signed
    token kind must also match ``authority``; a mismatch raises
    ``PermissionError``.
    """
    verifier_project = verifier_project_id.strip()
    _require_kind_for_authority(token, authority, verifier_project)
    binding = token.project_binding

    if binding is None:
        if allow_legacy_project and verifier_project and verifier_project != "platform":
            return ProjectBound(verifier_project)
        raise PermissionError("Token is missing a signed project binding")

    if isinstance(binding, ProjectBound):
        if not verifier_project or binding.project_id != verifier_project:
            raise PermissionError("Signed project binding does not match the verified key owner")
        return binding

    if authority is not VerifierAuthority.PLATFORM_HMAC or verifier_project != "platform":
        raise PermissionError("PlatformBound token was not verified by platform authority")
    return binding


__all__ = [
    "AuthRuntimePosture",
    "LEGACY_PROJECT_BINDING_MIGRATION_ENABLED",
    "VerifierAuthority",
    "resolve_auth_runtime_posture",
    "resolve_platform_hmac_secret",
    "resolve_verified_project_binding",
]
