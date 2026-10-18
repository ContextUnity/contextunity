"""gRPC interceptor for contextunity.router permission enforcement.
Maps each Router RPC method to the exact permission required
and validates the ContextToken carries that permission.
Delegates to ``contextunity.core.security.ServicePermissionInterceptor``
for unified enforcement logic. Router only owns the RPC_PERMISSION_MAP.
Convention:
    ``""`` (empty string) = identity-verified only.  The interceptor still
    validates the token (crypto, expiry, revocation) but does **not** require
    a specific permission.  The RPC handler is responsible for its own
    authorization.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, TypeVar, override

import grpc
from contextunity.core.permissions import Permissions
from contextunity.core.security import ServicePermissionInterceptor

if TYPE_CHECKING:
    from contextunity.router.core.config.main import RouterConfig

_RequestT = TypeVar("_RequestT")
_ResponseT = TypeVar("_ResponseT")

# ── RPC → Permission mapping ──────────────────────────────────

RPC_PERMISSION_MAP: dict[str, str] = {
    # Execution
    "ExecuteAgent": Permissions.ROUTER_EXECUTE,
    "StreamAgent": Permissions.ROUTER_EXECUTE,
    "ExecuteDispatcher": Permissions.ROUTER_EXECUTE,
    "StreamDispatcher": Permissions.ROUTER_EXECUTE,
    "ExecuteTool": Permissions.ROUTER_EXECUTE_TOOL,
    # Node Execution (Worker → Router callback)
    "ExecuteNode": Permissions.ROUTER_EXECUTE_NODE,
    # Registration & federated execution: handler-managed auth.
    # RegisterManifest requires tools:register:<project_id> inside the handler
    # after it reads the bundle project_id.
    "RegisterManifest": "",
    "ToolExecutorStream": "",
    # Introspection (read-only, sanitized)
    "IntrospectRegistrations": Permissions.ROUTER_INTROSPECT,
    # Local Router FaultSpool operator surface. Read-only views and mutations
    # use separate admin scopes; the handlers never accept a filesystem path.
    "GetFaultSpoolStatus": Permissions.ADMIN_READ,
    "ListFaultSpoolRecords": Permissions.ADMIN_READ,
    "ReplayFaultSpool": Permissions.ADMIN_WRITE,
    "DiscardFaultSpoolRecord": Permissions.ADMIN_WRITE,
    "PurgeFaultSpoolTerminalRecords": Permissions.ADMIN_WRITE,
    # Brain owns consolidation data; Router only admits the scoped trigger and
    # receipt views before forwarding to the matching Brain authority.
    "RunEngramConsolidation": "router:engram:consolidate",
    "GetEngramConsolidationStatus": "router:engram:read",
    "ExplainEngramConsolidation": "router:engram:read",
}


class RouterPermissionInterceptor(ServicePermissionInterceptor):
    """Router-specific permission interceptor.

    Thin wrapper around ``ServicePermissionInterceptor`` that pre-fills
    the Router RPC permission map and service name.

    Usage::

        interceptor = RouterPermissionInterceptor()
        server = grpc.aio.server(interceptors=[interceptor])
    """

    def __init__(self, *, shield_url: str = "", config: "RouterConfig | None" = None) -> None:
        """Pre-fill the Router RPC permission map and service name."""
        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Router",
            shield_url=shield_url,
            config=config,
            allow_local_platform_hmac=True,
        )

    @override
    async def intercept_service(
        self,
        continuation: Callable[
            [grpc.HandlerCallDetails],
            Awaitable[grpc.RpcMethodHandler[_RequestT, _ResponseT] | None],
        ],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler[_RequestT, _ResponseT] | None:
        """Leave RegisterManifest to its manifest-aware exact-project verifier."""
        method = handler_call_details.method or ""
        if method.endswith("/RegisterManifest"):
            return await continuation(handler_call_details)
        return await super().intercept_service(continuation, handler_call_details)


__all__ = [
    "RouterPermissionInterceptor",
    "RPC_PERMISSION_MAP",
]
