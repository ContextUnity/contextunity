"""CLI bootstrap session — apply HMAC bearer from supervisor env once per browser."""

from __future__ import annotations

from contextunity.core.config import get_env
from contextunity.core.permissions import Permissions
from starlette.requests import Request

from contextunity.forge.auth.hmac_identity import verify_dashboard_bearer
from contextunity.forge.auth.login import SESSION_AUTH_KEY, SESSION_TOKEN_KEY
from contextunity.forge.config import ForgeConfig


def apply_cli_bootstrap_session(request: Request, config: ForgeConfig) -> bool:
    """Copy ``CU_FORGE_BOOTSTRAP_BEARER`` into the browser session (CLI local up only).

    Returns True when a new session was established.
    """
    if request.session.get(SESSION_AUTH_KEY):
        return False
    bearer = (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip()
    if not bearer:
        return False
    token = verify_dashboard_bearer(bearer, config)
    if token is None or not token.has_permission(Permissions.ADMIN_READ):
        return False
    request.session[SESSION_AUTH_KEY] = True
    request.session[SESSION_TOKEN_KEY] = bearer
    return True


__all__ = ["apply_cli_bootstrap_session"]
