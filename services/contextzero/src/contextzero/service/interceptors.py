"""gRPC interceptor for ContextZero permission enforcement.

Maps each Zero RPC method to the exact permission required
and validates the ContextToken carries that permission.

Delegates to ``contextcore.security.ServicePermissionInterceptor``
for unified enforcement logic. Zero only owns the RPC_PERMISSION_MAP.
"""

from __future__ import annotations

from contextcore.permissions import Permissions
from contextcore.security import (
    EnforcementMode,
    ServicePermissionInterceptor,
    check_permission,
)

# ── RPC → Permission mapping ──────────────────────────────────

RPC_PERMISSION_MAP: dict[str, str] = {
    "Anonymize": Permissions.ZERO_ANONYMIZE,
    "Deanonymize": Permissions.ZERO_DEANONYMIZE,
    "ScanPII": Permissions.ZERO_CHECK_PII,
    "ProcessPrompt": Permissions.ZERO_ANONYMIZE,
    "DestroySession": Permissions.ZERO_ANONYMIZE,
    "GetStats": Permissions.ZERO_AUDIT,
}


def check_zero_permission(token, required: str) -> str | None:
    """Backward-compatible alias for ``check_permission``."""
    return check_permission(token, required)


class ZeroPermissionInterceptor(ServicePermissionInterceptor):
    """Zero-specific permission interceptor.

    Thin wrapper around ``ServicePermissionInterceptor`` that pre-fills
    the Zero RPC permission map and service name.

    Usage::

        interceptor = ZeroPermissionInterceptor(enforcement=EnforcementMode.WARN)
        server = grpc.aio.server(interceptors=[interceptor])
    """

    def __init__(self, *, enforcement: EnforcementMode | None = None) -> None:
        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Zero",
            enforcement=enforcement,
        )


__all__ = [
    "ZeroPermissionInterceptor",
    "RPC_PERMISSION_MAP",
    "check_zero_permission",
]
