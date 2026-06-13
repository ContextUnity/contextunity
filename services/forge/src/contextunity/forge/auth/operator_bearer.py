"""Operator bearer resolution — single path for HTTP dashboard, Brain admin, and MCP."""

from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING

from contextunity.core.config import get_env
from contextunity.core.tokens import ContextToken

if TYPE_CHECKING:
    from contextunity.forge.config import ForgeConfig

_operator_bearer: ContextVar[str | None] = ContextVar("forge_operator_bearer", default=None)


def set_request_operator_bearer(bearer: str | None) -> None:
    """Bind the active HTTP request bearer (middleware)."""
    _operator_bearer.set(bearer.strip() if bearer and bearer.strip() else None)


def resolve_operator_bearer_string() -> str:
    """Return operator bearer from request context or process env."""
    ctx = _operator_bearer.get()
    if ctx:
        return ctx
    for key in ("CU_FORGE_BOOTSTRAP_BEARER", "CU_FORGE_MCP_BEARER"):
        raw = (get_env(key) or "").strip()
        if raw:
            return raw
    return ""


def _verify_cli_local_hmac_bearer(bearer: str, config: ForgeConfig) -> ContextToken | None:
    """Verify a CLI-passed local HMAC bearer using the local stack secret."""
    if not config.local_mode:
        return None
    secret = config.security.project_secret.strip()
    if not secret:
        return None

    token_str = bearer.strip()
    if token_str.startswith("Bearer "):
        token_str = token_str[7:].strip()
    kid = token_str.rsplit(".", 2)[0] if "." in token_str else ""
    if ":" not in kid:
        return None
    project_id, key_version = kid.split(":", 1)
    if key_version != "hmac-001":
        return None

    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import verify_token_string

    return verify_token_string(token_str, HmacBackend(project_id, secret))


def resolve_context_token_from_bearer(bearer: str, config: ForgeConfig) -> ContextToken | None:
    """Verify an operator bearer and return its ContextToken."""
    from contextunity.core.token_utils import extract_and_verify_token_from_http_request

    class _Probe:
        headers = {"authorization": f"Bearer {bearer.strip()}"}

    verified = extract_and_verify_token_from_http_request(
        _Probe(),
        shield_url=config.shield_url,
        service_name="Forge",
        config=config,
    )
    if verified is not None:
        return verified
    return _verify_cli_local_hmac_bearer(bearer, config)


def resolve_operator_context_token(config: ForgeConfig) -> ContextToken | None:
    """Resolve token for the active operator bearer (env or HTTP request context)."""
    bearer = resolve_operator_bearer_string()
    if not bearer:
        return None
    return resolve_context_token_from_bearer(bearer, config)


__all__ = [
    "resolve_context_token_from_bearer",
    "resolve_operator_bearer_string",
    "resolve_operator_context_token",
    "set_request_operator_bearer",
]
