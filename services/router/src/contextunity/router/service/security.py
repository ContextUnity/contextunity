"""Security validation for dispatcher gRPC service."""

from __future__ import annotations

from contextunity.core import ContextToken, ContextUnit, get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions

logger = get_contextunit_logger(__name__)


def sanitize_for_struct(obj: object) -> object:
    """Recursively convert values to protobuf Struct-safe types.

    Struct only supports: None, bool, int, float, str, list, dict.
    Everything else is converted to str.
    """
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        return {str(k): sanitize_for_struct(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_for_struct(v) for v in obj]
    from typing import Dict, Protocol, runtime_checkable

    @runtime_checkable
    class ModelDumpable(Protocol):
        def model_dump(self) -> Dict[str, object]: ...

    @runtime_checkable
    class Dictable(Protocol):
        def dict(self) -> Dict[str, object]: ...

    if isinstance(obj, ModelDumpable):
        return sanitize_for_struct(obj.model_dump())
    if isinstance(obj, Dictable):
        return sanitize_for_struct(obj.dict())
    return str(obj)


def validate_dispatcher_access(
    unit: ContextUnit,
    context: object,
    *,
    permission: str = Permissions.ROUTER_EXECUTE,
    rpc_name: str = "ExecuteDispatcher",
) -> "ContextToken":
    """Validate dispatcher access token, scopes, and unit access.

    Prefers ``VerifiedAuthContext`` from interceptor (already cryptographically
    verified). Falls back to legacy extract for backward compatibility.

    Raises:
        SecurityError: If token is missing, expired, or lacks required permission.
            Maps to gRPC PERMISSION_DENIED via grpc_error_handler.
    """
    from contextunity.core.authz.context import get_auth_context
    from contextunity.core.authz.engine import authorize

    auth_ctx = get_auth_context()
    token = auth_ctx.token if auth_ctx else None

    # Security is always enforced (fail-closed)
    if token is None:
        raise SecurityError("Missing ContextToken — authentication required")
    if token.is_expired():
        raise SecurityError("ContextToken expired — please obtain a new token")

    # Use canonical authorize() engine
    decision = authorize(
        auth_ctx if auth_ctx is not None else token,
        permission=permission,
        service="router",
        rpc_name=rpc_name,
    )
    if decision.denied:
        raise SecurityError(decision.reason)

    # If caller provided unit scopes, enforce capability checks against unit.
    if unit.security and (unit.security.read or unit.security.write):
        try:
            from contextunity.core import TokenBuilder

            tb = TokenBuilder()
            tb.verify_unit_access(token, unit, operation="read")
        except PermissionError as e:
            raise SecurityError(str(e)) from e

    return token


__all__ = ["sanitize_for_struct", "validate_dispatcher_access"]
