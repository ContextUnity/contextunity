"""gRPC interceptor for contextunity.view admin permission enforcement.
Maps each Admin RPC method to the exact permission required
and validates the ContextToken carries that permission.
Delegates to ``contextunity.core.security.ServicePermissionInterceptor``
for unified enforcement logic. View only owns the RPC_PERMISSION_MAP.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.permissions import Permissions
from contextunity.core.security import ServicePermissionInterceptor

if TYPE_CHECKING:
    from contextunity.core.config import ServiceConfig as ViewConfig

# ── RPC → Permission mapping ──────────────────────────────────
# Read operations require admin:read. Write operations require admin:write.

RPC_PERMISSION_MAP: dict[str, str] = {
    # Service health & monitoring (read)
    "GetServiceHealth": Permissions.ADMIN_READ,
    "GetServiceMetrics": Permissions.ADMIN_READ,
    "CheckServiceConnectivity": Permissions.ADMIN_READ,
    # Memory (read)
    "GetMemoryStats": Permissions.ADMIN_READ,
    "GetMemoryLayerStats": Permissions.ADMIN_READ,
    "BrowseMemory": Permissions.ADMIN_READ,
    # Agent management (read)
    "ListAgents": Permissions.ADMIN_READ,
    "GetAgentConfig": Permissions.ADMIN_READ,
    "GetAgentActivity": Permissions.ADMIN_READ,
    # Agent management (write)
    "UpdateAgentPermissions": Permissions.ADMIN_WRITE,
    "UpdateAgentTools": Permissions.ADMIN_WRITE,
    # Traces & observability (read)
    "GetTraceDetails": Permissions.ADMIN_READ,
    "SearchTraces": Permissions.ADMIN_READ,
    "GetTraceChainOfThought": Permissions.ADMIN_READ,
    "GetTraceLangfuse": Permissions.ADMIN_READ,
    # Analytics (read)
    "GetSystemAnalytics": Permissions.ADMIN_READ,
    "GetErrorAnalytics": Permissions.ADMIN_READ,
    # Self-healing (admin — higher privilege)
    "DetectSystemErrors": Permissions.ADMIN_WRITE,
    "TriggerSelfHealing": Permissions.ADMIN_WRITE,
    "GetHealingStatus": Permissions.ADMIN_READ,
}


class ViewPermissionInterceptor(ServicePermissionInterceptor):
    """View/Admin-specific permission interceptor.

    Thin wrapper around ``ServicePermissionInterceptor`` that pre-fills
    the Admin RPC permission map and service name.

    Usage::

        interceptor = ViewPermissionInterceptor()
        server = grpc.aio.server(interceptors=[interceptor])
    """

    def __init__(self, *, shield_url: str = "", config: "ViewConfig | None" = None) -> None:
        """Initialize the view service permission interceptor."""
        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Admin",
            shield_url=shield_url,
            config=config,
        )


__all__ = [
    "ViewPermissionInterceptor",
    "RPC_PERMISSION_MAP",
]
