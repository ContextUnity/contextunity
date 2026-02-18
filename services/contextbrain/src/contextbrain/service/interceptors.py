"""gRPC interceptor for domain-specific permission enforcement.

Maps each Brain RPC method to the exact permission required
(brain:read, memory:write, trace:read, etc.) and validates
the ContextToken carries that permission + tenant access.
"""

from __future__ import annotations

import logging
from typing import Any

import grpc
from contextcore import ContextToken
from contextcore.permissions import Permissions

logger = logging.getLogger(__name__)


# ── RPC → Permission mapping ──────────────────────────────────

RPC_PERMISSION_MAP: dict[str, str] = {
    # Knowledge
    "Search": Permissions.BRAIN_READ,
    "IngestDocument": Permissions.BRAIN_WRITE,
    "GraphSearch": Permissions.BRAIN_READ,
    "GetTaxonomy": Permissions.BRAIN_READ,
    "DeleteDocument": Permissions.BRAIN_WRITE,
    # Memory
    "AddEpisode": Permissions.MEMORY_WRITE,
    "GetRecentEpisodes": Permissions.MEMORY_READ,
    "UpsertFact": Permissions.MEMORY_WRITE,
    "GetUserFacts": Permissions.MEMORY_READ,
    "RetentionCleanup": Permissions.MEMORY_WRITE,
    "GetEpisodeStats": Permissions.MEMORY_READ,
    # Traces
    "LogTrace": Permissions.TRACE_WRITE,
    "GetTraces": Permissions.TRACE_READ,
    # Commerce (via CommerceService — same server)
    "GetProduct": Permissions.BRAIN_READ,
    "UpsertProduct": Permissions.BRAIN_WRITE,
    "SearchProducts": Permissions.BRAIN_READ,
    "UpsertNewsPost": Permissions.BRAIN_WRITE,
    "GetNewsFeed": Permissions.BRAIN_READ,
    "CheckNewsPostExists": Permissions.BRAIN_READ,
}

# Skip these method prefixes (health checks, reflection)
SKIP_PREFIXES = (
    "grpc.health.v1",
    "grpc.reflection.v1",
)


def _extract_rpc_name(full_method: str) -> str:
    """Extract RPC name from fully-qualified method string.

    ``/brain.BrainService/Search`` → ``Search``
    """
    return full_method.rsplit("/", 1)[-1] if "/" in full_method else full_method


def _should_skip(method: str) -> bool:
    """Check if this method should skip permission checks."""
    return any(prefix in method for prefix in SKIP_PREFIXES)


def check_permission(
    token: ContextToken,
    required: str,
    *,
    tenant_id: str | None = None,
) -> str | None:
    """Check if token has the required permission and tenant access.

    Returns:
        None if allowed, or an error reason string if denied.
    """
    # Permission check
    if required not in token.permissions:
        # Check wildcards / inheritance
        try:
            from contextcore.permissions import expand_permissions

            expanded = expand_permissions(token.permissions)
            if required not in expanded:
                return f"missing permission: {required}"
        except ImportError:
            return f"missing permission: {required}"

    # Tenant isolation check
    if tenant_id and hasattr(token, "can_access_tenant"):
        if not token.can_access_tenant(tenant_id):
            return f"tenant access denied: {tenant_id}"

    return None


class BrainPermissionInterceptor(grpc.aio.ServerInterceptor):
    """gRPC server interceptor that enforces domain-specific permissions.

    Sits before all handlers and:
    1. Extracts ContextToken from gRPC metadata
    2. Maps the RPC method to its required permission
    3. Validates the token carries that permission
    4. Aborts with PERMISSION_DENIED if not

    When security is disabled, all requests pass through.

    Usage::

        interceptor = BrainPermissionInterceptor(security_enabled=True)
        server = grpc.aio.server(interceptors=[interceptor])
    """

    def __init__(self, *, security_enabled: bool = False) -> None:
        self._security_enabled = security_enabled

    async def intercept_service(
        self,
        continuation: Any,
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        """Intercept incoming gRPC calls for permission validation."""
        method = handler_call_details.method or ""

        # Skip health checks/reflection
        if _should_skip(method):
            return await continuation(handler_call_details)

        rpc_name = _extract_rpc_name(method)
        metadata = dict(handler_call_details.invocation_metadata or [])

        # ── LOGGING ───────────────────────────────────────────────────
        # Extract caller identity from ContextToken in metadata
        caller_id = "anonymous"
        tenant_info = ""

        token_str = metadata.get("x-context-token", "").strip()
        if not token_str:
            auth = metadata.get("authorization", "")
            if auth.startswith("Bearer "):
                token_str = auth[7:].strip()

        if token_str:
            try:
                from contextcore.token_utils import parse_token_string

                token = parse_token_string(token_str)
                if token:
                    caller_id = token.agent_id or token.token_id or "unknown"
                    if token.allowed_tenants:
                        tenant_info = f" tenants={list(token.allowed_tenants)}"
            except Exception:
                pass  # Don't break RPC flow for logging

        logger.info("RPC %s | caller=%s%s", rpc_name, caller_id, tenant_info)

        # ── SECURITY ──────────────────────────────────────────────────
        # Security disabled → pass through
        if not self._security_enabled:
            return await continuation(handler_call_details)

        # Map RPC to required permission
        rpc_name = _extract_rpc_name(method)
        required_permission = RPC_PERMISSION_MAP.get(rpc_name)

        if required_permission is None:
            # Unknown RPC — DENY (fail closed security)
            logger.warning(
                "BrainPermissionInterceptor: DENIED '%s' — RPC not mapped to permission",
                rpc_name,
            )

            async def _unmapped_rpc(request, context):
                await context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    f"RPC method '{rpc_name}' is not accessible (no permission mapped)",
                )

            return grpc.unary_unary_rpc_method_handler(_unmapped_rpc)

        # Extract token from metadata
        metadata = dict(handler_call_details.invocation_metadata or [])
        token_data = metadata.get("x-context-token") or metadata.get("authorization", "")

        if not token_data:
            logger.warning(
                "BrainPermissionInterceptor: DENIED '%s' — no token (requires %s)",
                rpc_name,
                required_permission,
            )

            async def _unauthenticated(request, context):
                await context.abort(
                    grpc.StatusCode.UNAUTHENTICATED,
                    f"Missing ContextToken for {rpc_name} (requires {required_permission})",
                )

            return grpc.unary_unary_rpc_method_handler(_unauthenticated)

        # Deserialize and validate permissions
        from contextcore.token_utils import parse_token_string

        try:
            raw_token = token_data.removeprefix("Bearer ").strip()
            token = parse_token_string(raw_token)
        except Exception as e:
            err_msg = str(e)
            logger.warning(
                "BrainPermissionInterceptor: invalid token for '%s': %s",
                rpc_name,
                err_msg,
            )

            async def _invalid_token(request, context):
                await context.abort(
                    grpc.StatusCode.UNAUTHENTICATED,
                    f"Invalid ContextToken for {rpc_name}: {err_msg}",
                )

            return grpc.unary_unary_rpc_method_handler(_invalid_token)

        denial = check_permission(token, required_permission)
        if denial:
            logger.warning(
                "BrainPermissionInterceptor: DENIED '%s' for token '%s' — %s",
                rpc_name,
                token.token_id,
                denial,
            )

            async def _permission_denied(request, context):
                await context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    f"Token '{token.token_id}' denied for {rpc_name}: {denial}",
                )

            return grpc.unary_unary_rpc_method_handler(_permission_denied)

        logger.debug(
            "BrainPermissionInterceptor: ALLOWED '%s' for token '%s'",
            rpc_name,
            token.token_id,
        )

        return await continuation(handler_call_details)


__all__ = [
    "BrainPermissionInterceptor",
    "RPC_PERMISSION_MAP",
    "check_permission",
]
