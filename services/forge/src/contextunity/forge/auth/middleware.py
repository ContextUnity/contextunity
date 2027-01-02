"""Forge HTTP ContextToken middleware — operator bearer only."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from contextunity.core import get_contextunit_logger
from contextunity.core.permissions import Permissions
from contextunity.core.token_utils import HTTP_TOKEN_HEADER
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp

from contextunity.forge.auth.operator_bearer import (
    reset_request_operator_bearer,
    resolve_browser_session,
    resolve_context_token_from_bearer,
    set_request_operator_bearer,
)
from contextunity.forge.auth.web_security import SAFE_METHODS
from contextunity.forge.config import get_config

if TYPE_CHECKING:
    from contextunity.core.tokens import ContextToken

    from contextunity.forge.config import ForgeConfig

logger = get_contextunit_logger(__name__)

_RequestHandler = Callable[[Request], Awaitable[Response]]

_PUBLIC_PATHS: frozenset[str] = frozenset({"/healthz", "/login/", "/logout/"})
# Writes only the caller's own saved views, so ``admin:read`` is enough.
_SELF_PREFERENCE_PATHS: frozenset[str] = frozenset({"/grid/preferences/"})
_STATE_KEY = "forge_token"


def _has_permission(token: ContextToken, permission: str) -> bool:
    return token.has_permission(permission)


def _missing_auth(*, html_redirect: Response | None = None) -> Response:
    if html_redirect is not None:
        return html_redirect
    return JSONResponse(
        {"error": "Authentication required", "code": "UNAUTHENTICATED"},
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(permission: str) -> Response:
    return JSONResponse(
        {"error": f"Insufficient permissions — {permission} required", "code": "FORBIDDEN"},
        status_code=403,
    )


def _is_public_path(path: str) -> bool:
    if path in _PUBLIC_PATHS:
        return True
    return path.startswith("/static/")


def _header_bearer(request: Request) -> str | None:
    """Return the one header credential, ``""`` if malformed or ambiguous, ``None`` if absent."""
    authorization = request.headers.getlist("authorization")
    context_token = request.headers.getlist(HTTP_TOKEN_HEADER)
    if not authorization and not context_token:
        return None
    if len(authorization) + len(context_token) != 1:
        return ""
    if context_token:
        return context_token[0].strip()
    scheme, _, credential = authorization[0].partition(" ")
    return credential.strip() if scheme == "Bearer" else ""


def _wants_html(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return False
    return "text/html" in accept or accept.startswith("*/*") or accept == ""


def _login_redirect(request: Request) -> RedirectResponse:
    """Redirect to login with path+query encoded as one ``next`` component (one decode)."""
    next_path = request.url.path
    query = request.url.query
    if query:
        next_path = f"{next_path}?{query}"
    return RedirectResponse(f"/login/?{urlencode({'next': next_path})}", status_code=302)


class ForgeAuthMiddleware(BaseHTTPMiddleware):
    """Starlette middleware — request bearer or opaque browser session only."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        config: ForgeConfig | None = None,
        write_paths: frozenset[str] | None = None,
    ) -> None:
        super().__init__(app)
        self._config = config
        self._write_paths = write_paths or frozenset()

    async def dispatch(self, request: Request, call_next: _RequestHandler) -> Response:
        # Enter request scope before any other work: the bootstrap bearer stays unreachable here.
        request_scope = set_request_operator_bearer(None)
        try:
            return await self._authorize(request, call_next)
        finally:
            reset_request_operator_bearer(request_scope)

    async def _authorize(self, request: Request, call_next: _RequestHandler) -> Response:
        config = self._config or get_config()
        path = request.url.path

        if _is_public_path(path):
            return await call_next(request)

        # A presented header is the whole credential: a browser session never covers for it.
        header = _header_bearer(request)
        if header is None:
            resolved = await resolve_browser_session(request.session, config)
        else:
            verified = await resolve_context_token_from_bearer(header, config)
            resolved = None if verified is None else (verified, header)
        if resolved is None:
            logger.warning("Forge: unauthenticated request to %s", path)
            redirect = None
            if header is None and not path.startswith("/api/") and _wants_html(request):
                redirect = _login_redirect(request)
            return _missing_auth(html_redirect=redirect)
        token, bearer = resolved

        required = self._required_permission(request.method, path)
        if not _has_permission(token, required):
            logger.warning(
                "Forge: token lacks %s on %s (has: %s)",
                required,
                path,
                token.permissions,
            )
            return _forbidden(required)

        _ = set_request_operator_bearer(bearer)
        request.state.forge_token = token
        return await call_next(request)

    def _required_permission(self, method: str, path: str) -> str:
        """Require ``admin:write`` on write paths and on every unsafe method but own preferences."""
        if path in self._write_paths:
            return Permissions.ADMIN_WRITE
        if method in SAFE_METHODS or path in _SELF_PREFERENCE_PATHS:
            return Permissions.ADMIN_READ
        return Permissions.ADMIN_WRITE


def get_token_from_request(request: Request) -> ContextToken | None:
    """Retrieve the pre-verified token attached by ``ForgeAuthMiddleware``."""
    return getattr(request.state, _STATE_KEY, None)


__all__ = ["ForgeAuthMiddleware", "get_token_from_request"]
