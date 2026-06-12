"""Forge dashboard login — HTML form + session cookie auth."""

from __future__ import annotations

import secrets
from urllib.parse import unquote

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import Permissions
from contextunity.core.token_utils import extract_and_verify_token_from_http_request
from contextunity.core.tokens import ContextToken
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from contextunity.forge.config import ForgeConfig, get_config
from contextunity.forge.dashboard.jinja_env import dashboard_templates

logger = get_contextunit_logger(__name__)

SESSION_AUTH_KEY = "forge_dashboard_auth"
SESSION_TOKEN_KEY = "context_token"
LOGIN_ROUTE_NAME = "forge_login"
LOGOUT_ROUTE_NAME = "forge_logout"

_templates = dashboard_templates()


def _safe_next_path(raw: str | None) -> str:
    if not raw:
        return "/"
    path = unquote(raw.strip())
    if not path.startswith("/") or path.startswith("//"):
        return "/"
    return path


def _login_context(*, error: str = "", next_path: str = "/") -> dict[str, str | bool]:
    cfg = get_config()
    return {
        "error": error,
        "next": next_path,
        "use_password": bool(cfg.dashboard_password),
    }


async def login_page(request: Request) -> Response:
    """Render the dashboard login form."""
    next_path = _safe_next_path(request.query_params.get("next"))
    return _templates.TemplateResponse(
        request,
        "auth/login.html",
        _login_context(next_path=next_path),
    )


async def login_submit(request: Request) -> Response:
    """Validate credentials and establish a browser session."""
    cfg = get_config()

    form = await request.form()
    next_path = _safe_next_path(str(form.get("next", "/")))

    if cfg.dashboard_password:
        password = str(form.get("password", ""))
        if not secrets.compare_digest(password, cfg.dashboard_password):
            return _templates.TemplateResponse(
                request,
                "auth/login.html",
                _login_context(error="Invalid password.", next_path=next_path),
                status_code=401,
            )
        request.session[SESSION_AUTH_KEY] = True
        logger.info("Forge dashboard session opened via password login")
        return RedirectResponse(next_path, status_code=302)

    token_raw = str(form.get("token", "")).strip()
    if not token_raw:
        return _templates.TemplateResponse(
            request,
            "auth/login.html",
            _login_context(error="Access token is required.", next_path=next_path),
            status_code=401,
        )

    verified = extract_and_verify_token_from_http_request(
        _TokenProbe(token_raw),
        shield_url=cfg.shield_url,
        service_name="Forge",
        config=cfg,
    )
    if verified is None or not verified.has_permission(Permissions.ADMIN_READ):
        return _templates.TemplateResponse(
            request,
            "auth/login.html",
            _login_context(error="Invalid or insufficient access token.", next_path=next_path),
            status_code=401,
        )

    request.session[SESSION_TOKEN_KEY] = token_raw
    request.session[SESSION_AUTH_KEY] = True
    logger.info("Forge dashboard session opened via access token")
    return RedirectResponse(next_path, status_code=302)


async def logout(request: Request) -> Response:
    """Clear the dashboard session."""
    request.session.pop(SESSION_AUTH_KEY, None)
    request.session.pop(SESSION_TOKEN_KEY, None)
    return RedirectResponse("/login/", status_code=302)


class _TokenProbe:
    """Minimal request shim so core HTTP token helpers can verify form tokens."""

    def __init__(self, token: str) -> None:
        self.headers = {"authorization": f"Bearer {token}"}


def resolve_dashboard_identity(config: ForgeConfig) -> ContextToken | None:
    """Return server-side identity after password login (Shield or HMAC)."""
    from contextunity.forge.auth.hmac_identity import resolve_dashboard_hmac_token
    from contextunity.forge.auth.session import get_forge_session

    try:
        return get_forge_session(config=config).get_admin_token()
    except ConfigurationError:
        return resolve_dashboard_hmac_token(config)


def login_routes() -> list[Route]:
    """Starlette routes for login/logout."""
    return [
        Route("/login/", login_page, methods=["GET"], name=LOGIN_ROUTE_NAME),
        Route("/login/", login_submit, methods=["POST"], name="forge_login_submit"),
        Route("/logout/", logout, methods=["GET", "POST"], name=LOGOUT_ROUTE_NAME),
    ]


__all__ = [
    "LOGIN_ROUTE_NAME",
    "LOGOUT_ROUTE_NAME",
    "SESSION_AUTH_KEY",
    "SESSION_TOKEN_KEY",
    "login_routes",
    "resolve_dashboard_identity",
]
