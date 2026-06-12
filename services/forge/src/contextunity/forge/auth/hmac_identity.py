"""HMAC-signed dashboard identity (Open Source path — no Shield session)."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import serialize_token, verify_token_string
from contextunity.core.tokens import ContextToken, TokenBuilder

if TYPE_CHECKING:
    from contextunity.forge.config import ForgeConfig

_DASHBOARD_PERMISSIONS: tuple[str, ...] = (
    Permissions.ADMIN_ALL,
    Permissions.ADMIN_READ,
    Permissions.ADMIN_WRITE,
    Permissions.BRAIN_READ,
    Permissions.TRACE_READ,
    Permissions.MEMORY_READ,
)

_cached_token: ContextToken | None = None
_cached_exp: float = 0.0


def hmac_backend_for_config(config: ForgeConfig) -> HmacBackend | None:
    """Build HmacBackend when ``CU_PROJECT_SECRET`` is configured."""
    secret = config.security.project_secret.strip()
    if not secret:
        return None
    return HmacBackend(config.project_id, secret)


def mint_dashboard_hmac_bearer(
    config: ForgeConfig,
    *,
    ttl_s: float = 86_400.0,
    agent_id: str = "forge:dashboard",
) -> str:
    """Mint a signed bearer string for Forge dashboard + Brain admin calls."""
    backend = hmac_backend_for_config(config)
    if backend is None:
        raise ConfigurationError(
            "CU_PROJECT_SECRET is required to mint HMAC dashboard tokens",
            code="CONFIGURATION_ERROR",
        )
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=_DASHBOARD_PERMISSIONS,
        ttl_s=ttl_s,
        agent_id=agent_id,
        user_id="forge-dashboard",
    )
    return serialize_token(token, backend=backend)


def mint_dashboard_hmac_bearer_for_project(
    project_id: str,
    project_secret: str,
    *,
    ttl_s: float = 86_400.0,
    agent_id: str = "forge:cli-bootstrap",
) -> str:
    """Mint bootstrap bearer for CLI subprocess env (no ForgeConfig load)."""
    if not project_secret.strip():
        raise ConfigurationError(
            "CU_PROJECT_SECRET is required to mint HMAC dashboard tokens",
            code="CONFIGURATION_ERROR",
        )
    backend = HmacBackend(project_id, project_secret.strip())
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=_DASHBOARD_PERMISSIONS,
        ttl_s=ttl_s,
        agent_id=agent_id,
        user_id="cli-local",
    )
    return serialize_token(token, backend=backend)


def verify_dashboard_bearer(bearer: str, config: ForgeConfig) -> ContextToken | None:
    """Verify a bearer string against the configured project HMAC secret."""
    backend = hmac_backend_for_config(config)
    if backend is None:
        return None
    return verify_token_string(bearer.strip(), backend)


def resolve_dashboard_hmac_token(config: ForgeConfig) -> ContextToken | None:
    """Return a cached verified HMAC dashboard token (minted on demand)."""
    global _cached_token, _cached_exp
    now = time.time()
    if _cached_token is not None and now < _cached_exp:
        return _cached_token
    backend = hmac_backend_for_config(config)
    if backend is None:
        return None
    bearer = mint_dashboard_hmac_bearer(config)
    token = verify_token_string(bearer, backend)
    if token is None:
        return None
    _cached_token = token
    _cached_exp = token.exp_unix if token.exp_unix is not None else now + 3600.0
    return token


def reset_dashboard_hmac_cache() -> None:
    """Clear cached HMAC token (tests)."""
    global _cached_token, _cached_exp
    _cached_token = None
    _cached_exp = 0.0


__all__ = [
    "mint_dashboard_hmac_bearer",
    "mint_dashboard_hmac_bearer_for_project",
    "resolve_dashboard_hmac_token",
    "reset_dashboard_hmac_cache",
    "verify_dashboard_bearer",
]
