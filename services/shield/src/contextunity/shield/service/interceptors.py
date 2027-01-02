"""gRPC interceptor for contextunity.shield permission enforcement.
Maps each Shield RPC method to the required permission and validates
the ContextToken carries that permission + tenant access.
Delegates to ``contextunity.core.security.ServicePermissionInterceptor``
for unified enforcement logic. Shield only owns the RPC_PERMISSION_MAP.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, TypeVar, override

import grpc
from contextunity.core.permissions import Permissions
from contextunity.core.security import (
    ServicePermissionInterceptor,
)
from contextunity.shield.key_derivation import KeyPurpose

if TYPE_CHECKING:
    from contextunity.shield.config import ShieldConfig
    from contextunity.shield.db import ShieldDB

_RequestT = TypeVar("_RequestT")
_ResponseT = TypeVar("_ResponseT")

# ── RPC → Permission mapping ──────────────────────────────────

RPC_PERMISSION_MAP: dict[str, str] = {
    # Firewall
    "Scan": Permissions.SHIELD_CHECK,
    # Secrets
    "GetSecret": "shield:secrets:read",
    "PutSecret": "shield:secrets:write",
    "ListSecrets": "shield:secrets:read",
    "RotateSecret": "shield:secrets:write",
    "Encrypt": Permissions.SHIELD_TRACE_ARTIFACT_PROTECT,
    "Decrypt": Permissions.SHIELD_TRACE_ARTIFACT_PROTECT,
    # Per-project PKI
    "IssueSessionToken": Permissions.SHIELD_SESSION_TOKEN_ISSUE,
    "GetProjectPublicKey": Permissions.SHIELD_PROJECT_KEY_READ,
    "RotateProjectKey": Permissions.SHIELD_PROJECT_KEY_ROTATE,
    "SyncProjectPolicy": Permissions.SHIELD_POLICY_WRITE,
    # Admin
    "GetStats": Permissions.SHIELD_CHECK,
}

_PKI_AUTH_BYPASS_METHODS = frozenset(
    {
        "/contextunity.shield.ShieldService/IssueSessionToken",
        "/contextunity.shield.ShieldService/GetProjectPublicKey",
        "/contextunity.shield.ShieldService/RotateProjectKey",
        "/contextunity.shield.ShieldService/SyncProjectPolicy",
    }
)


class ShieldPermissionInterceptor(ServicePermissionInterceptor):
    """Shield-specific permission interceptor.

    Thin wrapper around ``ServicePermissionInterceptor`` that pre-fills
    the Shield RPC permission map and service name.

    Usage::

        interceptor = ShieldPermissionInterceptor()
        server = grpc.aio.server(interceptors=[interceptor])
    """

    _db: ShieldDB | None

    def __init__(self, *, shield_url: str = "", config: ShieldConfig | None = None) -> None:
        """Configure Shield RPC permissions and the shared token validator.

        Args:
            shield_url: Shield endpoint used by the shared interceptor.
            config: Shield settings; loaded from the environment when omitted.
        """
        if config is None:
            from contextunity.shield.config import load_shield_config

            config = load_shield_config()
        self._shield_config: ShieldConfig = config
        from contextunity.core.auth_posture import resolve_auth_runtime_posture

        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Shield",
            shield_url=shield_url,
            config=config,
            posture=resolve_auth_runtime_posture(
                local_mode=config.local_mode,
                shield_enabled=True,
            ),
            allow_local_platform_hmac=False,
        )

        # Keep a lazy db connection
        self._db = None

    def _get_db(self) -> ShieldDB:
        """Open the local Shield database on first access and reuse it."""
        if self._db is None:
            from contextunity.shield.db import ShieldDB

            config = self._shield_config
            db_path = getattr(config, "shield_db_path", "") or "data/shield.db"
            master_key = getattr(config, "shield_master_key", "")
            self._db = ShieldDB(
                db_path,
                master_key=master_key,
                dev_mode=config.dev_mode,
                key_version=config.key_version(KeyPurpose.SESSION_MATERIAL),
            )
        return self._db

    @override
    async def _build_verifier_backend(self, token_str: str):
        """Resolve a project signing key from the local Shield database.

        Args:
            token_str: Signed token whose key identifier names the project.

        Returns:
            Ed25519 verifier, or ``None`` for an invalid token identifier,
            unknown project key, or unavailable backend import.
        """
        parts = token_str.rsplit(".", 2)
        if len(parts) != 3:
            return None

        kid = parts[0]
        if ":" not in kid:
            return None

        project_id, _key_version = kid.split(":", 1)

        db = self._get_db()

        key_info = db.get_public_key(project_id)
        if not key_info:
            return None

        pub_b64, _algorithm, _kid = key_info

        try:
            from contextunity.shield.signing import Ed25519Backend

            return Ed25519Backend(public_key_b64=pub_b64, kid=kid)
        except ImportError:
            return None

    @override
    async def intercept_service(
        self,
        continuation: Callable[
            [grpc.HandlerCallDetails],
            Awaitable[grpc.RpcMethodHandler[_RequestT, _ResponseT] | None],
        ],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler[_RequestT, _ResponseT] | None:
        """Route PKI RPCs to handlers with their own authentication checks.

        Other RPCs use the shared permission interceptor.

        Args:
            continuation: gRPC handler resolver.
            handler_call_details: Incoming RPC method metadata.

        Returns:
            Resolved handler or ``None`` when gRPC has no matching method.
        """
        method = handler_call_details.method or ""

        # Shield's PKI endpoints verify authorization themselves against SQLite DB
        # because the generic interceptor doesn't have access to their local HMAC secrets.
        # SyncProjectPolicy uses admin token auth (not ContextToken), so it must also bypass.
        if method in _PKI_AUTH_BYPASS_METHODS:
            return await continuation(handler_call_details)

        return await super().intercept_service(continuation, handler_call_details)


__all__ = [
    "ShieldPermissionInterceptor",
    "RPC_PERMISSION_MAP",
]
