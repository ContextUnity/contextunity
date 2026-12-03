"""Forge dashboard login — paste operator bearer into session."""

from __future__ import annotations

from time import time
from urllib.parse import unquote

from contextunity.core import get_contextunit_logger
from contextunity.core.permissions import Permissions
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
from contextunity.forge.auth.session_keys import SESSION_AUTH_KEY, SESSION_ID_KEY
from contextunity.forge.auth.session_store import get_forge_session_store
from contextunity.forge.auth.web_security import clear_csrf_token, rotate_csrf_token
from contextunity.forge.config import get_config
from contextunity.forge.dashboard.jinja_env import dashboard_templates

logger = get_contextunit_logger(__name__)

LOGIN_ROUTE_NAME = "forge_login"
LOGOUT_ROUTE_NAME = "forge_logout"

_templates = dashboard_templates()
_MAX_NEXT_DECODE_ROUNDS = 4


def _safe_next_path(raw: str | None) -> str:
    """Return ``raw`` when its fully percent-decoded form is a same-origin path, else ``/``.

    Plain string checks (never raising) reject backslash, ASCII control/whitespace, anything
    but a single leading ``/`` (any scheme or authority), and undecodable-in-4-rounds targets.
    """
    if not raw:
        return "/"
    decoded = raw
    for _ in range(_MAX_NEXT_DECODE_ROUNDS):
        once = unquote(decoded)
        if once == decoded:
            break
        decoded = once
    else:
        return "/"
    if any(ch == "\\" or ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in decoded):
        return "/"
    if not decoded.startswith("/") or decoded.startswith("//"):
        return "/"
    return raw


def _login_context(*, error: str = "", next_path: str = "/") -> dict[str, str]:
    return {"error": error, "next": next_path}


async def login_page(request: Request) -> Response:
    """Render the dashboard login form."""
    next_path = _safe_next_path(request.query_params.get("next"))

    if request.session.get(SESSION_AUTH_KEY):
        session_id = request.session.get(SESSION_ID_KEY)
        if isinstance(session_id, str) and session_id:
            store = get_forge_session_store()
            bearer = store.get(session_id)
            token = resolve_context_token_from_bearer(bearer, get_config()) if bearer else None
            if token is not None and token.has_permission(Permissions.ADMIN_READ):
                return RedirectResponse(next_path, status_code=302)
            store.revoke(session_id)
        request.session.pop(SESSION_AUTH_KEY, None)
        request.session.pop(SESSION_ID_KEY, None)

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

    token_ttl = None if verified.exp_unix is None else verified.exp_unix - time()
    request.session[SESSION_ID_KEY] = get_forge_session_store().create(
        token_raw,
        ttl_seconds=token_ttl,
    )
    request.session[SESSION_AUTH_KEY] = True
    _ = rotate_csrf_token(request)
    logger.info("Forge dashboard session opened via access token")
    return RedirectResponse(next_path, status_code=302)


async def logout(request: Request) -> Response:
    """Revoke the server-side session, drop session keys and CSRF token; POST only."""
    session_id = request.session.pop(SESSION_ID_KEY, None)
    if isinstance(session_id, str):
        get_forge_session_store().revoke(session_id)
    request.session.pop(SESSION_AUTH_KEY, None)
    clear_csrf_token(request)
    return RedirectResponse("/login/", status_code=302)


def login_routes() -> list[Route]:
    """Starlette routes for login/logout."""
    return [
        Route("/login/", login_page, methods=["GET"], name=LOGIN_ROUTE_NAME),
        Route("/login/", login_submit, methods=["POST"], name="forge_login_submit"),
        Route("/logout/", logout, methods=["POST"], name=LOGOUT_ROUTE_NAME),
    ]


__all__ = [
    "LOGIN_ROUTE_NAME",
    "LOGOUT_ROUTE_NAME",
    "SESSION_AUTH_KEY",
    "SESSION_ID_KEY",
    "login_routes",
]
