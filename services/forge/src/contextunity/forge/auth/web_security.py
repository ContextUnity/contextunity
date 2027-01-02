"""Forge web-security middleware — CSRF synchronizer token, CSP nonce, HTML security headers."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Mapping
from http.cookies import SimpleCookie
from types import MappingProxyType

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from contextunity.forge.auth.session_keys import SESSION_CSRF_KEY

_CSRF_COOKIE_NAME = "csrftoken"
_CSRF_HEADER_NAME = "x-csrftoken"
_CSRF_FORM_FIELD = "csrf_token"

SAFE_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
_FORM_CONTENT_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data")
_MAX_FORM_BODY_BYTES = 1024 * 1024
_CSP_NONCE_STATE_KEY = "csp_nonce"
ECHARTS_SCRIPT_URL = "https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"
# Every external script Forge may load, with the SRI digest of its published npm file.
PINNED_SCRIPTS: Mapping[str, str] = MappingProxyType(
    {
        "https://unpkg.com/htmx.org@1.9.10": (
            "sha384-D1Kt99CQMDuVetoL1lrYwg5t+9QdHe7NLX/SoJYkXDFfX37iInKRy5xLSi8nO7UC"
        ),
        ECHARTS_SCRIPT_URL: (
            "sha384-BQKzmHvQLMCAnL3UtDBA1Al5tFjsCz1wrMlIUA1wkzo14DYkRWjywW+p9pCj0cwd"
        ),
    }
)
_CSP_STATIC_DIRECTIVES = (
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def ensure_csrf_token(request: HTTPConnection) -> str:
    """Return the session CSRF token, minting and storing one when the session has none."""
    token = request.session.get(SESSION_CSRF_KEY)
    if isinstance(token, str) and token:
        return token
    return rotate_csrf_token(request)


def rotate_csrf_token(request: HTTPConnection) -> str:
    """Store and return a fresh random CSRF token in the signed session."""
    token = secrets.token_urlsafe(32)
    request.session[SESSION_CSRF_KEY] = token
    return token


def clear_csrf_token(request: HTTPConnection) -> None:
    """Remove the CSRF token from the session; the mirrored cookie is expired on response."""
    _ = request.session.pop(SESSION_CSRF_KEY, None)


def csp_nonce(request: HTTPConnection) -> str:
    """Return the per-request CSP nonce; raises ``RuntimeError`` when the middleware did not run."""
    nonce: object = getattr(request.state, _CSP_NONCE_STATE_KEY, None)
    if not isinstance(nonce, str):
        raise RuntimeError("CSP nonce missing: ForgeWebSecurityMiddleware is not installed")
    return nonce


def _content_security_policy(nonce: str) -> str:
    script_src = " ".join(("'self'", f"'nonce-{nonce}'", *PINNED_SCRIPTS))
    return f"default-src 'self'; script-src {script_src}; {_CSP_STATIC_DIRECTIVES}"


def pin_script_integrity(html: str) -> str:
    """Add the pinned SRI digest to the bare catalog script tags that grid-view-spec writes."""
    for url, digest in PINNED_SCRIPTS.items():
        html = html.replace(
            f'<script src="{url}"></script>',
            f'<script src="{url}" integrity="{digest}" crossorigin="anonymous"></script>',
        )
    return html


def _csrf_cookie(token: str | None, *, secure: bool) -> str:
    cookie: SimpleCookie = SimpleCookie()
    cookie[_CSRF_COOKIE_NAME] = token or ""
    morsel = cookie[_CSRF_COOKIE_NAME]
    morsel["path"] = "/"
    morsel["samesite"] = "Strict"
    if secure:
        morsel["secure"] = True
    if token is None:
        morsel["max-age"] = 0
    return morsel.OutputString()


def _replay_body(body: bytes, receive: Receive) -> Receive:
    pending = True

    async def replay() -> Message:
        nonlocal pending
        if pending:
            pending = False
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replay


async def _read_body(receive: Receive) -> bytes:
    body = bytearray()
    while True:
        message = await receive()
        body.extend(message.get("body", b""))
        if len(body) > _MAX_FORM_BODY_BYTES:
            raise ValueError("form body exceeds the CSRF parse limit")
        if message["type"] != "http.request" or not message.get("more_body", False):
            return bytes(body)


async def _verified_receive(request: Request, receive: Receive) -> Receive | None:
    """Return a body-replaying receive when the CSRF token matches the session, else ``None``."""
    expected = request.session.get(SESSION_CSRF_KEY)
    if not isinstance(expected, str) or not expected:
        return None
    provided = request.headers.get(_CSRF_HEADER_NAME)
    if provided is None and request.headers.get("content-type", "").startswith(_FORM_CONTENT_TYPES):
        body = await _read_body(receive)
        async with Request(request.scope, _replay_body(body, receive)).form() as form:
            field = form.get(_CSRF_FORM_FIELD)
        provided = field if isinstance(field, str) else None
        receive = _replay_body(body, receive)
    if provided is None or not hmac.compare_digest(provided.encode(), expected.encode()):
        return None
    return receive


class ForgeWebSecurityMiddleware:
    """Enforce CSRF on every unsafe request and add CSP/security headers to HTML responses.

    Needs ``SessionMiddleware`` outside it. A missing, wrong, or unparseable token (malformed
    form, body over 1 MiB) gets 403 ``CSRF_FAILED``, never a 500. The session token is mirrored
    to a ``SameSite=Strict`` ``csrftoken`` cookie whose ``Secure`` flag follows ``https_only``.
    """

    def __init__(self, app: ASGIApp, *, https_only: bool) -> None:
        self._app = app
        self._https_only = https_only

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request = Request(scope)
        nonce = secrets.token_urlsafe(16)
        setattr(request.state, _CSP_NONCE_STATE_KEY, nonce)

        if request.method not in SAFE_METHODS:
            try:
                verified = await _verified_receive(request, receive)
            except (HTTPException, MultiPartException, ValueError):
                verified = None
            if verified is None:
                response = JSONResponse(
                    {"error": "CSRF token missing or invalid", "code": "CSRF_FAILED"},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
            receive = verified

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if headers.get("content-type", "").startswith("text/html"):
                    headers["content-security-policy"] = _content_security_policy(nonce)
                    headers["x-content-type-options"] = "nosniff"
                    headers["referrer-policy"] = "same-origin"
                token = request.session.get(SESSION_CSRF_KEY)
                session_token = token if isinstance(token, str) and token else None
                if session_token != request.cookies.get(_CSRF_COOKIE_NAME):
                    headers.append(
                        "set-cookie", _csrf_cookie(session_token, secure=self._https_only)
                    )
            await send(message)

        await self._app(scope, receive, send_with_security_headers)


__all__ = [
    "ECHARTS_SCRIPT_URL",
    "PINNED_SCRIPTS",
    "SAFE_METHODS",
    "ForgeWebSecurityMiddleware",
    "clear_csrf_token",
    "csp_nonce",
    "ensure_csrf_token",
    "pin_script_integrity",
    "rotate_csrf_token",
]
