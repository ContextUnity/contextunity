"""Forge HTTP ContextToken middleware — Starlette (WS-3).

Protected routes require ``admin:read`` (mutations: ``admin:write``).
Unauthenticated HTML requests redirect to ``/login/``.
CLI ``local up`` passes ``CU_FORGE_BOOTSTRAP_BEARER`` (HMAC-minted) — not a bypass flag.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from urllib.parse import quote

from contextunity.core import get_contextunit_logger
from contextunity.core.permissions import Permissions
from contextunity.core.token_utils import (
    build_verifier_backend_from_token_string,
    extract_and_verify_token_from_http_request,
    verify_token_string,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp

from contextunity.forge.auth.bootstrap import apply_cli_bootstrap_session
from contextunity.forge.auth.login import (
    SESSION_AUTH_KEY,
    SESSION_TOKEN_KEY,
    resolve_dashboard_identity,
)
from contextunity.forge.config import get_config

if TYPE_CHECKING:
    from contextunity.core.tokens import ContextToken

    from contextunity.forge.config import ForgeConfig

logger = get_contextunit_logger(__name__)

_RequestHandler = Callable[[Request], Awaitable[Response]]

_PUBLIC_PATHS: frozenset[str] = frozenset({"/healthz", "/login/", "/logout/"})
_WRITE_PATHS: frozenset[str] = frozenset()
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


def _wants_html(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return False
    return "text/html" in accept or accept.startswith("*/*") or accept == ""


def _login_redirect(request: Request) -> RedirectResponse:
    next_path = quote(request.url.path, safe="/")
    query = request.url.query
    if query:
        next_path = f"{next_path}?{query}"
    return RedirectResponse(f"/login/?next={next_path}", status_code=302)


class ForgeAuthMiddleware(BaseHTTPMiddleware):
    """Starlette middleware that verifies ContextToken on every request."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        config: ForgeConfig | None = None,
        write_paths: frozenset[str] | None = None,
    ) -> None:
        super().__init__(app)
        self._config = config
        self._write_paths = write_paths or _WRITE_PATHS

    async def dispatch(self, request: Request, call_next: _RequestHandler) -> Response:
        config = self._config or get_config()
        path = request.url.path

        if _is_public_path(path):
            return await call_next(request)

        _ = apply_cli_bootstrap_session(request, config)

        token = self._resolve_token(request, config)
        if token is None:
            logger.warning("Forge: unauthenticated request to %s", path)
            redirect = None
            if not path.startswith("/api/") and _wants_html(request):
                redirect = _login_redirect(request)
            return _missing_auth(html_redirect=redirect)

        required = (
            Permissions.ADMIN_WRITE if path in self._write_paths else Permissions.ADMIN_READ
        )
        if not _has_permission(token, required):
            logger.warning(
                "Forge: token lacks %s on %s (has: %s)",
                required,
                path,
                token.permissions,
            )
            return _forbidden(required)

        request.state.forge_token = token
        return await call_next(request)

    def _resolve_token(self, request: Request, config: ForgeConfig) -> ContextToken | None:
        session = request.session
        if session.get(SESSION_AUTH_KEY):
            stored = session.get(SESSION_TOKEN_KEY)
            if isinstance(stored, str) and stored.strip():
                verified = extract_and_verify_token_from_http_request(
                    _SessionTokenProbe(stored),
                    shield_url=config.shield_url,
                    service_name="Forge",
                    config=config,
                )
                if verified is not None:
                    return verified
            return resolve_dashboard_identity(config)

        return extract_and_verify_token_from_http_request(
            request,
            shield_url=config.shield_url,
            service_name="Forge",
            config=config,
        )


class _SessionTokenProbe:
    def __init__(self, token: str) -> None:
        self.headers = {"authorization": f"Bearer {token}"}


def get_token_from_request(request: Request) -> ContextToken | None:
    """Retrieve the pre-verified token attached by ``ForgeAuthMiddleware``."""
    return getattr(request.state, _STATE_KEY, None)


def verify_grpc_token(bearer: str, *, config: ForgeConfig | None = None) -> ContextToken | None:
    """Verify a raw bearer string for gRPC contexts."""
    from contextunity.forge.config import get_config

    cfg = config or get_config()

    backend = build_verifier_backend_from_token_string(
        bearer,
        shield_url=cfg.shield_url,
        service_name="Forge",
        config=cfg,
    )
    if backend is None:
        return None
    return verify_token_string(bearer, backend)


__all__ = ["ForgeAuthMiddleware", "get_token_from_request", "verify_grpc_token"]
