"""Django authentication verifiers for the federated tools MCP HTTP/ASGI transport."""

from __future__ import annotations

import io
import logging
import secrets
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from enum import Enum
from http.cookies import SimpleCookie
from typing import Self, override

from asgiref.sync import sync_to_async
from contextunity.core.config.env import get_env
from contextunity.core.narrowing import object_attr
from contextunity.core.operator_credentials import is_loopback_host

from django.conf import settings as django_settings
from django.core.exceptions import DisallowedHost
from django.core.handlers.asgi import ASGIRequest
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.http.request import HttpHeaders, split_domain_port, validate_host
from django.middleware.csrf import CsrfViewMiddleware

logger = logging.getLogger("contextunity.django.tools.auth")

_AUTH_SCHEMES = ("Bearer ", "Token ")
_DEFAULT_SESSION_COOKIE_NAME = "sessionid"
_SAFE_FETCH_SITES = frozenset({"same-origin", "same-site", "none"})


def _string_setting(name: str) -> str:
    """Return a string-valued Django setting, or empty string when unset/unconfigured."""
    if not django_settings.configured:
        return ""
    value: object = getattr(django_settings, name, "")
    return value if isinstance(value, str) else ""


def session_cookie_name() -> str:
    """Return the configured Django session cookie name."""
    return _string_setting("SESSION_COOKIE_NAME") or _DEFAULT_SESSION_COOKIE_NAME


def extract_cookie_value(cookie_header: str | None, name: str) -> str | None:
    """Extract a named cookie value from a raw HTTP ``Cookie`` header."""
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except Exception:
        return None
    morsel = cookie.get(name)
    if morsel is None:
        return None
    return morsel.value or None


def _expected_bearer_token() -> str:
    """Resolve the dedicated ``CU_DJANGO_MCP_BEARER`` token from Django settings or env."""
    return _string_setting("CU_DJANGO_MCP_BEARER").strip() or (get_env("CU_DJANGO_MCP_BEARER") or "").strip()


def is_valid_bearer_token(auth_header: str | None) -> bool:
    """Validate a ``Bearer``/``Token`` header against ``CU_DJANGO_MCP_BEARER``.

    Django's ``settings.SECRET_KEY`` is explicitly rejected under all configurations.
    """
    if not auth_header:
        return False
    supplied = ""
    for scheme in _AUTH_SCHEMES:
        if auth_header.startswith(scheme):
            supplied = auth_header.removeprefix(scheme).strip()
            break
    if not supplied:
        return False
    supplied_bytes = supplied.encode("utf-8")
    django_secret_key = _string_setting("SECRET_KEY")
    if django_secret_key and secrets.compare_digest(supplied_bytes, django_secret_key.encode("utf-8")):
        return False
    expected = _expected_bearer_token()
    if not expected:
        return False
    return secrets.compare_digest(supplied_bytes, expected.encode("utf-8"))


def is_staff_session_authorized_sync(session_key: str | None) -> bool:
    """Validate a Django session key for an active authenticated staff/superuser."""
    if not session_key:
        return False
    try:
        from django.contrib.auth import get_user
        from django.contrib.sessions.backends.db import SessionStore

        request = HttpRequest()
        request.session = SessionStore(session_key=session_key)
        user = get_user(request)
        return (
            object_attr(user, "is_authenticated") is True
            and object_attr(user, "is_active") is True
            and (object_attr(user, "is_staff") is True or object_attr(user, "is_superuser") is True)
        )
    except Exception:
        logger.warning("Failed to validate Django session for MCP")
        return False


async def is_staff_session_authorized(session_key: str | None) -> bool:
    """Async wrapper validating an active authenticated Django staff/superuser session."""
    return await sync_to_async(is_staff_session_authorized_sync, thread_sensitive=True)(session_key)


def is_mcp_request_authorized_sync(session_key: str | None, auth_header: str | None) -> bool:
    """Validate a supplied ``Authorization`` header or, in its absence, a Django staff session (sync)."""
    if auth_header is not None:
        return is_valid_bearer_token(auth_header)
    return is_staff_session_authorized_sync(session_key)


async def is_mcp_request_authorized(session_key: str | None, auth_header: str | None) -> bool:
    """Validate a supplied ``Authorization`` header or, in its absence, a Django staff session (async)."""
    if auth_header is not None:
        return is_valid_bearer_token(auth_header)
    return await is_staff_session_authorized(session_key)


class McpHttpRejection(Enum):
    """Closed set of fail-closed MCP HTTP POST rejections as ``(status, error, detail)``."""

    CLIENT = (403, "Forbidden client.", "Unauthenticated MCP access is limited to loopback clients.")
    HOST = (403, "Forbidden host.", "Host header is missing, malformed, or not allowed.")
    ORIGIN = (403, "Forbidden origin.", "Cross-origin MCP requests are not allowed.")
    CONTENT_TYPE = (415, "Unsupported media type.", "Content-Type must be application/json.")
    CSRF = (403, "CSRF verification failed.", "Sessions need a CSRF token header and, on HTTPS, Origin or Referer.")
    UNAUTHORIZED = (401, "Unauthorized MCP access.", "Provide a valid Django session cookie or Authorization header.")

    def __init__(self, status: int, error: str, detail: str) -> None:
        self.status = status
        self.payload: dict[str, object] = {"error": error, "detail": detail}


class _McpPostRequest(ASGIRequest):
    """Header-only Django request bound to its actual ``Host`` that records repeated singleton fields."""

    def __new__(cls, headers: Iterable[tuple[bytes, bytes]], scope: Mapping[str, object]) -> Self:
        return object.__new__(cls)

    def __init__(self, headers: Iterable[tuple[bytes, bytes]], scope: Mapping[str, object]) -> None:
        fields = [(name.lower(), value) for name, value in headers if b"_" not in name]
        counts = Counter(HttpHeaders.to_wsgi_name(name.decode("latin-1")) for name, _ in fields)
        self._duplicate_meta = frozenset(key for key, count in counts.items() if count > 1)
        super().__init__({**scope, "method": "POST", "path": "/", "headers": fields}, io.BytesIO())

    def is_repeated(self, *meta_keys: str) -> bool:
        """Return whether any of the named ``META`` fields arrived more than once."""
        return not self._duplicate_meta.isdisjoint(meta_keys)

    def _set_content_type_params(self, meta: dict[str, str]) -> None:
        """Keep one bare media type: Django's parameter parser raises on hostile parameters."""
        media_type = "" if self.is_repeated("CONTENT_TYPE") else meta.get("CONTENT_TYPE", "")
        self.content_type = media_type.partition(";")[0].strip().lower()
        self.content_params = {}

    @override
    def get_host(self) -> str:
        host = "" if self.is_repeated("HTTP_HOST") else self.headers.get("Host", "")
        domain, _ = split_domain_port(host)
        allowed = django_settings.ALLOWED_HOSTS
        if not domain or not (validate_host(domain, allowed) if allowed else is_loopback_host(domain)):
            raise DisallowedHost("Host is missing, malformed, or not allowed.")
        return host

    @override
    def get_port(self) -> str:
        """Return the client-facing port: trusted forwarded, transport, ``Host``, then scheme default."""
        if django_settings.USE_X_FORWARDED_PORT and "X-Forwarded-Port" in self.headers:
            return super().get_port()
        transport_port = str(self.META["SERVER_PORT"])
        if transport_port != "0" and self.scheme == self.scope["scheme"]:
            return transport_port
        return split_domain_port(self.get_host())[1] or ("443" if self.is_secure() else "80")


class _McpCsrfMiddleware(CsrfViewMiddleware):
    """Django Origin, HTTPS Referer, and CSRF token policy without ``CSRF_FAILURE_VIEW`` rendering."""

    def _reject(self, request: HttpRequest, reason: str) -> HttpResponseForbidden:
        return HttpResponseForbidden(reason)


class _OriginVerified(Exception):
    """Signal that Django accepted the Origin and would verify the CSRF token next."""


class _McpOriginMiddleware(_McpCsrfMiddleware):
    """Django Origin policy alone: stops before token, cookie, and session access."""

    def _check_token(self, request: HttpRequest) -> None:
        raise _OriginVerified


def _proxy_ssl_header() -> tuple[str, ...]:
    """Return the ``META`` name of the configured ``SECURE_PROXY_SSL_HEADER``, without its trusted value."""
    setting = django_settings.SECURE_PROXY_SSL_HEADER
    return (setting[0],) if setting else ()


def check_mcp_post(
    headers: Iterable[tuple[bytes, bytes]],
    *,
    client_host: str | None,
    scheme: str,
    server: tuple[str, int | None] | None,
    auth_verifier: Callable[[str | None, str | None], bool] | None,
) -> McpHttpRejection | None:
    """Return the first failed MCP POST guard, or ``None`` when the request may be dispatched.

    ``auth_verifier=None`` disables authentication and admits loopback clients only. A supplied
    ``Authorization`` header is authoritative: the session cookie is considered only in its absence and
    only after Django CSRF verification. A verifier or session store that raises is unauthorized.
    """
    if auth_verifier is None and not is_loopback_host(client_host or ""):
        return McpHttpRejection.CLIENT
    request = _McpPostRequest(headers, {"scheme": scheme, "server": server if server and server[1] else None})
    try:
        _ = request.get_host()
    except DisallowedHost:
        return McpHttpRejection.HOST
    fetch_site = request.headers.get("Sec-Fetch-Site", "none")
    if request.is_repeated("HTTP_SEC_FETCH_SITE") or fetch_site not in _SAFE_FETCH_SITES:
        return McpHttpRejection.ORIGIN
    if "Origin" in request.headers:
        if request.is_repeated("HTTP_ORIGIN", *_proxy_ssl_header()):
            return McpHttpRejection.ORIGIN
        try:
            _ = _McpOriginMiddleware(HttpResponse).process_view(request, HttpResponse, (), {})
            return McpHttpRejection.ORIGIN
        except _OriginVerified:
            pass
    if request.content_type != "application/json":
        return McpHttpRejection.CONTENT_TYPE
    if auth_verifier is None:
        return None
    try:
        return _check_credentials(request, auth_verifier)
    except Exception as error:
        logger.warning("MCP credential verification failed: %s", type(error).__name__)
        return McpHttpRejection.UNAUTHORIZED


def _check_credentials(
    request: _McpPostRequest, auth_verifier: Callable[[str | None, str | None], bool]
) -> McpHttpRejection | None:
    auth_header = request.headers.get("Authorization")
    session_key: str | None = None
    if request.is_repeated("HTTP_AUTHORIZATION"):
        return McpHttpRejection.UNAUTHORIZED
    if auth_header is None:
        session_key = extract_cookie_value(request.headers.get("Cookie"), session_cookie_name())
        if session_key is None:
            return McpHttpRejection.UNAUTHORIZED
        if request.is_repeated(django_settings.CSRF_HEADER_NAME, *_proxy_ssl_header()):
            return McpHttpRejection.CSRF
        port_key = ["HTTP_X_FORWARDED_PORT"] if django_settings.USE_X_FORWARDED_PORT else []
        if "Origin" not in request.headers and request.is_secure() and request.is_repeated("HTTP_REFERER", *port_key):
            return McpHttpRejection.CSRF
        from django.contrib.sessions.backends.db import SessionStore

        request.session = SessionStore(session_key=session_key)
        if _McpCsrfMiddleware(HttpResponse).process_view(request, HttpResponse, (), {}) is not None:
            return McpHttpRejection.CSRF
    return None if auth_verifier(session_key, auth_header) else McpHttpRejection.UNAUTHORIZED


__all__ = [
    "McpHttpRejection",
    "check_mcp_post",
    "extract_cookie_value",
    "is_mcp_request_authorized",
    "is_mcp_request_authorized_sync",
    "is_staff_session_authorized",
    "is_staff_session_authorized_sync",
    "is_valid_bearer_token",
    "session_cookie_name",
]
