"""Cached Shield session identity for ContextForge.

Forge never calls ``mint_service_token``. Operators provision the project via
``contextshield create-forge``; runtime acquires attenuated session tokens through
Shield ``IssueSessionToken`` (HMAC bootstrap).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend, _request_session_token
from contextunity.core.token_utils import (
    build_verifier_backend_from_token_string,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken, TokenBuilder

from contextunity.forge.config import ForgeConfig, get_config

_SESSION_TTL_S = 3600.0

_FORGE_BRAIN_READ: tuple[str, ...] = (
    Permissions.BRAIN_READ,
    Permissions.TRACE_READ,
    Permissions.MEMORY_READ,
)

_FORGE_ADMIN_READ: tuple[str, ...] = (Permissions.ADMIN_READ,)

_FORGE_INGESTION: tuple[str, ...] = (
    Permissions.BRAIN_READ,
    Permissions.BRAIN_WRITE,
    Permissions.MEMORY_READ,
    Permissions.MEMORY_WRITE,
)


@dataclass
class _ScopeCache:
    bearer: str = ""
    verified: ContextToken | None = None


@dataclass
class ForgeSession:
    """Cached Shield session / bootstrap identity for the contextforge project."""

    _config: ForgeConfig
    _started: bool = False
    _brain: _ScopeCache = field(default_factory=_ScopeCache)
    _admin: _ScopeCache = field(default_factory=_ScopeCache)
    _ingestion: _ScopeCache = field(default_factory=_ScopeCache)

    async def startup(self) -> None:
        """Acquire attenuated session tokens from Shield."""
        project_secret = self._config.security.project_secret
        if not project_secret:
            raise ConfigurationError(
                "CU_PROJECT_SECRET is required for Forge session — run `contextshield create-forge`"
            )

        shield_url = self._config.shield_url.strip()
        if not shield_url:
            raise ConfigurationError(
                "CU_SHIELD_GRPC_URL / shield_url is required for Forge session (IssueSessionToken)"
            )

        hmac_backend = HmacBackend(self._config.project_id, project_secret)
        tenant = self._config.brain_tenant

        self._brain.bearer = await self._issue_session(
            hmac_backend,
            shield_url,
            permissions=_FORGE_BRAIN_READ,
            allowed_tenants=(tenant,),
            agent_id="forge:brain-read",
        )
        self._admin.bearer = await self._issue_session(
            hmac_backend,
            shield_url,
            permissions=_FORGE_ADMIN_READ,
            allowed_tenants=(tenant,),
            agent_id="forge:admin-read",
        )
        self._ingestion.bearer = await self._issue_session(
            hmac_backend,
            shield_url,
            permissions=_FORGE_INGESTION,
            allowed_tenants=(tenant,),
            agent_id="forge:lab-ingestion",
        )
        self._started = True

    async def shutdown(self) -> None:
        """Clear cached session material."""
        self._brain = _ScopeCache()
        self._admin = _ScopeCache()
        self._ingestion = _ScopeCache()
        self._started = False

    def get_brain_token(self, *, tenant_id: str | None = None) -> ContextToken:
        """Return verified Brain-read session token."""
        _ = tenant_id  # tenant enforced at IssueSessionToken; optional override in WS-7 full
        return self._verified(self._brain, "brain")

    def get_admin_token(self) -> ContextToken:
        """Return verified admin:read session token for Admin gRPC."""
        return self._verified(self._admin, "admin")

    def get_ingestion_token(self) -> ContextToken:
        """Return verified token for Lab doc ingestion (brain/memory write)."""
        return self._verified(self._ingestion, "ingestion")

    def _verified(self, scope: _ScopeCache, label: str) -> ContextToken:
        if not self._started or not scope.bearer:
            raise ConfigurationError(
                f"ForgeSession not started — call startup() before get_{label}_token()"
            )
        if scope.verified is not None:
            return scope.verified
        token = self._verify_bearer(scope.bearer)
        if token is None:
            raise ConfigurationError(f"Failed to verify Forge {label} session token")
        scope.verified = token
        return token

    def _verify_bearer(self, bearer: str) -> ContextToken | None:
        backend = build_verifier_backend_from_token_string(
            bearer,
            shield_url=self._config.shield_url,
            service_name="Forge",
            config=self._config,
        )
        if backend is None:
            return None
        return verify_token_string(bearer, backend)

    async def _issue_session(
        self,
        hmac_backend: HmacBackend,
        shield_url: str,
        *,
        permissions: Iterable[str],
        allowed_tenants: Iterable[str],
        agent_id: str,
    ) -> str:
        requested = TokenBuilder().mint_root(
            user_ctx={},
            permissions=tuple(permissions),
            ttl_s=_SESSION_TTL_S,
            allowed_tenants=tuple(allowed_tenants),
            agent_id=agent_id,
        )

        def _call_shield() -> tuple[str, str, float]:
            return _request_session_token(
                self._config.project_id,
                shield_url,
                hmac_backend,
                requested_token=requested,
            )

        session_token, _kid, _expires_at = await asyncio.to_thread(_call_shield)
        if not session_token:
            raise ConfigurationError(
                f"Shield IssueSessionToken returned empty token for agent '{agent_id}'"
            )
        return session_token


_session: ForgeSession | None = None


def get_forge_session(*, config: ForgeConfig | None = None) -> ForgeSession:
    """Return the process-wide ForgeSession singleton."""
    global _session
    if _session is None:
        _session = ForgeSession(config or get_config())
    return _session


def reset_forge_session() -> None:
    """Reset singleton (tests)."""
    global _session
    _session = None


__all__ = ["ForgeSession", "get_forge_session", "reset_forge_session"]
