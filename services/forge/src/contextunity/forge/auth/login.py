"""Forge dashboard login — paste operator bearer into session."""

from __future__ import annotations

from urllib.parse import unquote

from contextunity.core import get_contextunit_logger
from contextunity.core.permissions import Permissions
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from contextunity.forge.auth.bootstrap import apply_env_bootstrap_session
from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_TOKEN_KEY
from contextunity.forge.config import get_config
from contextunity.forge.dashboard.jinja_env import dashboard_templates

logger = get_contextunit_logger(__name__)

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


def _login_context(*, error: str = "", next_path: str = "/") -> dict[str, str]:
    return {"error": error, "next": next_path}


async def login_page(request: Request) -> Response:
    """Render the dashboard login form."""
    cfg = get_config()
    next_path = _safe_next_path(request.query_params.get("next"))

    if apply_env_bootstrap_session(request, cfg) or request.session.get(SESSION_AUTH_KEY):
        return RedirectResponse(next_path, status_code=302)

    return _templates.TemplateResponse(
        request,
        "auth/login.html",
        _login_context(next_path=next_path),
    )


async def login_submit(request: Request) -> Response:
    """Validate pasted bearer and establish a browser session."""
    cfg = get_config()
    form = await request.form()
    next_path = _safe_next_path(str(form.get("next", "/")))
    token_raw = str(form.get("token", "")).strip()

    if not token_raw:
        return _templates.TemplateResponse(
            request,
            "auth/login.html",
            _login_context(error="Access token is required.", next_path=next_path),
            status_code=401,
        )

    verified = resolve_context_token_from_bearer(token_raw, cfg)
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
]
