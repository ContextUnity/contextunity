"""Apply operator bearer from env into Forge HTTP session."""

from __future__ import annotations

from contextunity.core.config import get_env
from contextunity.core.operator_credentials import is_loopback_host
from contextunity.core.permissions import Permissions
from starlette.requests import Request

from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_TOKEN_KEY
from contextunity.forge.config import ForgeConfig


def _establish_session(request: Request, bearer: str, config: ForgeConfig) -> bool:
    token = resolve_context_token_from_bearer(bearer, config)
    if token is None or not token.has_permission(Permissions.ADMIN_READ):
        return False
    request.session[SESSION_AUTH_KEY] = True
    request.session[SESSION_TOKEN_KEY] = bearer
    return True


def apply_env_bootstrap_session(request: Request, config: ForgeConfig) -> bool:
    """Seed session from env only for loopback-local CLI handoff."""

    if request.session.get(SESSION_AUTH_KEY):
        return False
    host = (get_env("FORGE_HTTP_HOST") or "127.0.0.1").strip()
    if not is_loopback_host(host):
        return False
    bearer = (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip()
    if not bearer:
        return False
    return _establish_session(request, bearer, config)


__all__ = ["apply_env_bootstrap_session"]
