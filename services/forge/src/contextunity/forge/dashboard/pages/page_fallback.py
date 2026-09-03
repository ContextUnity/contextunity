"""Shared failure policy for dashboard page context owners."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)

_TOKEN_RELOGIN_HINT = (
    "operator token expired or revoked — run `contextunity local auth login` and reload"
)


def log_page_fallback(builder: str, exc: BaseException) -> str | None:
    """Log a page fallback and return the safe operator-auth hint when applicable."""
    from contextunity.core.exceptions import PlatformServiceError, SecurityError

    message = str(exc)
    if isinstance(exc, (PlatformServiceError, SecurityError)) and (
        "UNAUTHENTICATED" in message or "token expired" in message or "token revoked" in message
    ):
        logger.warning("%s: %s", builder, _TOKEN_RELOGIN_HINT)
        return _TOKEN_RELOGIN_HINT
    logger.warning("%s: unavailable (%s: %s)", builder, type(exc).__name__, exc)
    return None
