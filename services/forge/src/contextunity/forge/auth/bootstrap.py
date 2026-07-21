"""Apply a loopback-only operator bearer from env into an opaque Forge session."""

from __future__ import annotations

from time import time

from contextunity.core.config import get_env
from contextunity.core.operator_credentials import is_loopback_host
from contextunity.core.permissions import Permissions
from starlette.requests import Request

from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_ID_KEY
from contextunity.forge.auth.session_store import get_forge_session_store
from contextunity.forge.config import ForgeConfig


def _revoke_session(request: Request) -> None:
    session_id = request.session.get(SESSION_ID_KEY)
    if isinstance(session_id, str):
        get_forge_session_store().revoke(session_id)
    request.session.pop(SESSION_AUTH_KEY, None)
    request.session.pop(SESSION_ID_KEY, None)


def _establish_session(request: Request, bearer: str, config: ForgeConfig) -> bool:
    token = resolve_context_token_from_bearer(bearer, config)
    if token is None or not token.has_permission(Permissions.ADMIN_READ):
        return False
    token_ttl = None if token.exp_unix is None else token.exp_unix - time()
    request.session[SESSION_AUTH_KEY] = True
    request.session[SESSION_ID_KEY] = get_forge_session_store().create(
        bearer,
        ttl_seconds=token_ttl,
    )
    return True


def _session_token_is_valid(request: Request, config: ForgeConfig) -> bool:
    """True when the opaque session resolves to a verifiable, non-expired token."""
    session_id = request.session.get(SESSION_ID_KEY)
    if not isinstance(session_id, str) or not session_id:
        return False
    stored = get_forge_session_store().get(session_id)
    if not stored:
        return False
    token = resolve_context_token_from_bearer(stored, config)
    return token is not None and not token.is_expired()


def apply_env_bootstrap_session(request: Request, config: ForgeConfig) -> bool:
    """Seed a loopback browser session from the local CLI bootstrap bearer."""
    if request.session.get(SESSION_AUTH_KEY) and _session_token_is_valid(request, config):
        return False
    host = (get_env("FORGE_HTTP_HOST") or "127.0.0.1").strip()
    if not is_loopback_host(host):
        return False
    bearer = (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip()
    if not bearer:
        return False
    _revoke_session(request)
    return _establish_session(request, bearer, config)


__all__ = ["apply_env_bootstrap_session"]
