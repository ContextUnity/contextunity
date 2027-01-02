"""Forge operator bearer verification and request-scoped bearer resolution."""

from __future__ import annotations

from collections.abc import MutableMapping
from contextvars import ContextVar, Token
from dataclasses import replace
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.auth_posture import (
    LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
    VerifierAuthority,
    resolve_verified_project_binding,
)
from contextunity.core.config import get_env
from contextunity.core.engram_service_binding import is_finite_timestamp
from contextunity.core.parsing import json_loads
from contextunity.core.security.backend_resolver import build_verifier_backend, is_token_revoked
from contextunity.core.token_utils.contracts import is_token_payload_dict
from contextunity.core.token_utils.serialization import token_from_payload_dict
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_ID_KEY
from contextunity.forge.auth.session_store import get_forge_session_store

if TYPE_CHECKING:
    from contextunity.forge.config import ForgeConfig

logger = get_contextunit_logger(__name__)

_SERVICE_NAME = "Forge"

# ``None`` means no HTTP request is active; an empty string is a request without a credential.
_operator_bearer: ContextVar[str | None] = ContextVar("forge_operator_bearer", default=None)


def set_request_operator_bearer(bearer: str | None) -> Token[str | None]:
    """Enter HTTP request scope with its verified bearer, or none, and return the reset token."""
    return _operator_bearer.set((bearer or "").strip())


def reset_request_operator_bearer(token: Token[str | None]) -> None:
    """Restore the bearer context that was active before a request."""
    _operator_bearer.reset(token)


def resolve_operator_bearer_string() -> str:
    """Return the request bearer, or ``CU_FORGE_BOOTSTRAP_BEARER`` outside HTTP requests only.

    Inside a request without a verified credential the result is empty.
    """
    request_bearer = _operator_bearer.get()
    if request_bearer is not None:
        return request_bearer
    return (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip()


async def resolve_context_token_from_bearer(
    bearer: str, config: ForgeConfig
) -> ContextToken | None:
    """Verify exactly ``bearer`` and return its token carrying the resolved project binding.

    Returns ``None`` when the posture admits no verifier, or when the signature, payload, finite
    expiry, project binding, or revocation check fails.
    """
    backend = await build_verifier_backend(
        bearer,
        shield_url=config.shield_url,
        service_name=_SERVICE_NAME,
        config=config,
        allow_local_platform_hmac=True,
    )
    payload = backend.verify(bearer) if backend is not None else None
    if payload is None:
        return None

    project_id, _, key_version = bearer.rsplit(".", 2)[0].partition(":")
    try:
        claims = json_loads(payload)
        if not is_token_payload_dict(claims):
            return None
        token = token_from_payload_dict(claims)
        if not is_finite_timestamp(token.exp_unix):
            logger.warning("Forge: rejecting a token without a finite expiry")
            return None
        binding = resolve_verified_project_binding(
            token,
            authority=(
                VerifierAuthority.SHIELD_PROJECT
                if "session" in key_version
                else VerifierAuthority.PLATFORM_HMAC
            ),
            verifier_project_id=project_id,
            allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
        )
    except (PermissionError, TypeError, ValueError) as exc:
        logger.warning("Forge: rejecting verified token claims: %s", type(exc).__name__)
        return None

    token = replace(token, project_binding=binding)
    revoked = await is_token_revoked(token, service_name=_SERVICE_NAME, config=config)
    # The clock is read after the last I/O: a token can expire while Redis or Shield answers.
    return None if revoked or token.is_expired() else token


async def resolve_browser_session(
    session: MutableMapping[str, object], config: ForgeConfig
) -> tuple[ContextToken, str] | None:
    """Return the verified token and bearer of a browser session that is live after verification.

    A session that fails is revoked in the store and its keys are dropped from ``session``.
    """
    if not session.get(SESSION_AUTH_KEY):
        return None
    store = get_forge_session_store()
    session_id = session.get(SESSION_ID_KEY)
    if isinstance(session_id, str) and session_id:
        bearer = store.get(session_id)
        token = await resolve_context_token_from_bearer(bearer, config) if bearer else None
        # A logout or the session deadline can end the session while the verifier waits.
        if bearer and token is not None and store.get(session_id) == bearer:
            return token, bearer
        store.revoke(session_id)
    _ = session.pop(SESSION_AUTH_KEY, None)
    _ = session.pop(SESSION_ID_KEY, None)
    return None


__all__ = [
    "resolve_browser_session",
    "resolve_context_token_from_bearer",
    "resolve_operator_bearer_string",
    "reset_request_operator_bearer",
    "set_request_operator_bearer",
]
