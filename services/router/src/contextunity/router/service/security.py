"""Security validation for dispatcher gRPC service."""

from __future__ import annotations

from contextunity.core import ContextToken, ContextUnit, get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions

logger = get_contextunit_logger(__name__)


def sanitize_for_struct(obj: object) -> object:
    """Recursively coerce values into protobuf ``Struct``-safe types.

    Handles nested dicts, lists, Pydantic models (``model_dump``),
    and legacy ``dict()`` objects. Unsupported types are stringified.

    Args:
        obj: Arbitrary nested structure.

    Returns:
        Same structure with all values safe for ``google.protobuf.Struct``.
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
        """Structural type for Pydantic v2+ models with ``model_dump``."""

        def model_dump(self) -> Dict[str, object]:
            """Serialize model to a plain dict.

            Returns:
                Dict of field name to value.
            """
            ...

    @runtime_checkable
    class Dictable(Protocol):
        """Structural type for objects with a legacy ``dict()`` method."""

        def dict(self) -> Dict[str, object]:
            """Serialize to a plain dict (Pydantic v1 style).

            Returns:
                Dict of field name to value.
            """
            ...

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
    """Validate access token, permissions, and unit-level capability.

    Enforces fail-closed: missing or expired tokens always reject.
    Uses the canonical ``authorize()`` engine for permission checks.

    Args:
        unit: Incoming ContextUnit with optional security scopes.
        context: gRPC request context (unused directly, kept for API contract).
        permission: Required permission string.
        rpc_name: RPC method name for audit logging.

    Returns:
        Validated ``ContextToken``.

    Raises:
        SecurityError: If authentication or authorization fails.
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
