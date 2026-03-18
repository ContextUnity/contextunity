"""gRPC interceptor for ContextShield permission enforcement.

Maps each Shield RPC method to the required permission and validates
the ContextToken carries that permission + tenant access.

Delegates to ``contextcore.security.ServicePermissionInterceptor``
for unified enforcement logic. Shield only owns the RPC_PERMISSION_MAP.
"""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.security import (
    ServicePermissionInterceptor,
)

# ── RPC → Permission mapping ──────────────────────────────────

RPC_PERMISSION_MAP: dict[str, str] = {
    # Firewall
    "Scan": Permissions.SHIELD_CHECK,
    # Secrets
    "GetSecret": "shield:secrets:read",
    "PutSecret": "shield:secrets:write",
    "ListSecrets": "shield:secrets:read",
    "RotateSecret": "shield:secrets:write",
    "Encrypt": "shield:secrets:read",
    "Decrypt": "shield:secrets:read",
    # Policy & Compliance
    "EvaluatePolicy": Permissions.SHIELD_CHECK,
    "CheckCompliance": Permissions.SHIELD_CHECK,
    "RecordAudit": "shield:audit:write",
    # Token management
    "MintToken": "shield:token:mint",
    "VerifyToken": Permissions.SHIELD_CHECK,
    "RevokeToken": "shield:token:revoke",
    # Per-project PKI
    "IssueSessionToken": Permissions.SHIELD_SESSION_TOKEN_ISSUE,
    "GetProjectPublicKey": Permissions.SHIELD_PROJECT_KEY_READ,
    "RotateProjectKey": Permissions.SHIELD_PROJECT_KEY_ROTATE,
    # Admin
    "GetStats": Permissions.SHIELD_CHECK,
}


class ShieldPermissionInterceptor(ServicePermissionInterceptor):
    """Shield-specific permission interceptor.

    Thin wrapper around ``ServicePermissionInterceptor`` that pre-fills
    the Shield RPC permission map and service name.

    Usage::

        interceptor = ShieldPermissionInterceptor()
        server = grpc.aio.server(interceptors=[interceptor])
    """

    def __init__(self, *, shield_url: str = "") -> None:
        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Shield",
            shield_url=shield_url,
        )


__all__ = [
    "ShieldPermissionInterceptor",
    "RPC_PERMISSION_MAP",
]
