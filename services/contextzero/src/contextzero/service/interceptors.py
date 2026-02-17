"""gRPC interceptor for ContextZero permission enforcement.

Maps each Zero RPC method to the exact permission required
and validates the ContextToken carries that permission.

Follows the same pattern as Brain's BrainPermissionInterceptor.
"""

from __future__ import annotations

import logging
from typing import Any

import grpc
from contextcore import ContextToken
from contextcore.permissions import Permissions, expand_permissions

logger = logging.getLogger(__name__)


# ── RPC → Permission mapping ──────────────────────────────────

RPC_PERMISSION_MAP: dict[str, str] = {
    "Anonymize": Permissions.ZERO_ANONYMIZE,
    "Deanonymize": Permissions.ZERO_DEANONYMIZE,
    "ScanPII": Permissions.ZERO_CHECK_PII,
    "ProcessPrompt": Permissions.ZERO_ANONYMIZE,
    "DestroySession": Permissions.ZERO_ANONYMIZE,
    "GetStats": Permissions.ZERO_AUDIT,
}

# Skip these method prefixes (health checks, reflection)
SKIP_PREFIXES = (
    "grpc.health.v1",
    "grpc.reflection.v1",
)


def _extract_rpc_name(full_method: str) -> str:
    """Extract RPC name from fully-qualified method string.

    ``/zero.ZeroService/Anonymize`` → ``Anonymize``
    """
    return full_method.rsplit("/", 1)[-1] if "/" in full_method else full_method


def _should_skip(method: str) -> bool:
    """Check if this method should skip permission checks."""
    return any(prefix in method for prefix in SKIP_PREFIXES)


def check_zero_permission(
    token: ContextToken,
    required: str,
) -> str | None:
    """Check if token has the required permission.

    Returns:
        None if allowed, or an error reason string if denied.
    """
    if required in token.permissions:
        return None

    # Check with inheritance expansion
    expanded = expand_permissions(token.permissions)
    if required in expanded:
        return None

    return f"missing permission: {required}"


class ZeroPermissionInterceptor(grpc.aio.ServerInterceptor):
    """gRPC server interceptor that enforces Zero-specific permissions.

    When security is disabled, all requests pass through.

    Usage::

        interceptor = ZeroPermissionInterceptor(security_enabled=True)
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
        if not self._security_enabled:
            return await continuation(handler_call_details)

        method = handler_call_details.method or ""

        if _should_skip(method):
            return await continuation(handler_call_details)

        rpc_name = _extract_rpc_name(method)
        required_permission = RPC_PERMISSION_MAP.get(rpc_name)

        if required_permission is None:
            logger.warning(
                "ZeroPermissionInterceptor: unmapped RPC '%s', allowing",
                rpc_name,
            )
            return await continuation(handler_call_details)

        # Extract token from metadata
        metadata = dict(handler_call_details.invocation_metadata or [])
        token_data = metadata.get("x-context-token") or metadata.get("authorization", "")

        if not token_data:
            logger.warning(
                "ZeroPermissionInterceptor: DENIED '%s' — no token (requires %s)",
                rpc_name,
                required_permission,
            )

            # Return UNAUTHENTICATED instead of silently passing through
            async def _unauthenticated(request, context):
                await context.abort(
                    grpc.StatusCode.UNAUTHENTICATED,
                    f"Missing ContextToken for {rpc_name} (requires {required_permission})",
                )

            return grpc.unary_unary_rpc_method_handler(_unauthenticated)

        # Deserialize and validate permissions
        from contextcore.token_utils import parse_token_string

        try:
            token_str = token_data.removeprefix("Bearer ").strip()
            token = parse_token_string(token_str)
        except Exception as e:
            err_msg = str(e)
            logger.warning(
                "ZeroPermissionInterceptor: invalid token for '%s': %s",
                rpc_name,
                err_msg,
            )

            async def _invalid_token(request, context):
                await context.abort(
                    grpc.StatusCode.UNAUTHENTICATED,
                    f"Invalid ContextToken for {rpc_name}: {err_msg}",
                )

            return grpc.unary_unary_rpc_method_handler(_invalid_token)

        denial = check_zero_permission(token, required_permission)
        if denial:
            logger.warning(
                "ZeroPermissionInterceptor: DENIED '%s' for token '%s' — %s",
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
            "ZeroPermissionInterceptor: ALLOWED '%s' for token '%s'",
            rpc_name,
            token.token_id,
        )

        return await continuation(handler_call_details)


__all__ = [
    "ZeroPermissionInterceptor",
    "RPC_PERMISSION_MAP",
    "check_zero_permission",
]
