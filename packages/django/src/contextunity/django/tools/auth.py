"""Django authentication verifiers for the federated tools MCP HTTP/ASGI transport."""

from __future__ import annotations

import logging
import secrets
from http.cookies import SimpleCookie

from asgiref.sync import sync_to_async
from contextunity.core.config.env import get_env
from contextunity.core.narrowing import object_attr

from django.conf import settings as django_settings

logger = logging.getLogger("contextunity.django.tools.auth")

_AUTH_SCHEMES = ("Bearer ", "Token ")
_DEFAULT_SESSION_COOKIE_NAME = "sessionid"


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
    """Resolve the dedicated ``CU_PROJECT_SECRET`` token from Django settings or env."""
    configured = _string_setting("CU_PROJECT_SECRET").strip()
    if configured:
        return configured
    return get_env("CU_PROJECT_SECRET") or ""


def is_valid_bearer_token(auth_header: str | None) -> bool:
    """Validate a ``Bearer``/``Token`` header against ``CU_PROJECT_SECRET``.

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
    django_secret_key = _string_setting("SECRET_KEY")
    if django_secret_key and secrets.compare_digest(supplied, django_secret_key):
        return False
    expected = _expected_bearer_token()
    if not expected:
        return False
    return secrets.compare_digest(supplied, expected)


def is_staff_session_authorized_sync(session_key: str | None) -> bool:
    """Validate a Django session key for an active authenticated staff/superuser."""
    if not session_key:
        return False
    try:
        from django.contrib.auth import get_user
        from django.contrib.sessions.backends.db import SessionStore
        from django.http import HttpRequest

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
    """Validate a dedicated bearer token or an active Django staff session (sync)."""
    if is_valid_bearer_token(auth_header):
        return True
    return is_staff_session_authorized_sync(session_key)


async def is_mcp_request_authorized(session_key: str | None, auth_header: str | None) -> bool:
    """Validate a dedicated bearer token or an active Django staff session (async)."""
    if is_valid_bearer_token(auth_header):
        return True
    return await is_staff_session_authorized(session_key)


__all__ = [
    "extract_cookie_value",
    "is_mcp_request_authorized",
    "is_mcp_request_authorized_sync",
    "is_staff_session_authorized",
    "is_staff_session_authorized_sync",
    "is_valid_bearer_token",
    "session_cookie_name",
]
