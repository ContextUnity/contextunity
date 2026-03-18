"""Access control + token primitives (ContextUnit protocol).

This module re-exports ContextToken from contextcore and provides
``AccessManager`` via the canonical ``contextcore.authz`` implementation.

The canonical ContextToken implementation is in contextcore.tokens.
The canonical AccessManager implementation is in contextcore.authz.access_manager.

NOTE: legacy ``contextrouter.security.token_builder`` has been removed (no shims).
NOTE: ``require_permission`` decorator is kept here for backward compatibility.
"""

from __future__ import annotations

from typing import Any, Callable, Literal

from contextcore import ContextToken, ContextUnit, TokenBuilder
from contextcore.authz import AccessManager as _CoreAccessManager

from contextrouter.core import get_core_config

# Re-export from contextcore for convenience
__all__ = ["ContextToken", "TokenBuilder", "require_permission", "AccessManager"]


def require_permission(permission: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator for enforcing permissions at provider boundaries.

    Additionally, when a ContextUnit is present:
    - Ensures unit.payload.token_id matches token for audit-trail consistency
    - Validates token against unit.security scopes if present
    """

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            token = kwargs.get("token")
            if not isinstance(token, ContextToken):
                raise PermissionError("Missing token")
            if permission not in token.permissions:
                raise PermissionError(f"Missing permission: {permission}")

            env = kwargs.get("unit") or kwargs.get("data")
            if isinstance(env, ContextUnit):
                # Ensure token_id is set for audit trails
                payload = env.payload or {}
                token_id = payload.get("token_id")
                if token_id is None:
                    if env.payload is None:
                        env.payload = {}
                    env.payload["token_id"] = token.token_id
                elif token_id != token.token_id:
                    raise PermissionError("ContextUnit.token_id does not match token")

                # Validate against security scopes if present
                if env.security.read or env.security.write:
                    builder = TokenBuilder()
                    # Determine operation from function name or default to read
                    op: Literal["read", "write"] = (
                        "write" if "write" in fn.__name__ or "sink" in fn.__name__ else "read"
                    )
                    builder.verify_unit_access(token, env, operation=op)

            return await fn(*args, **kwargs)

        return wrapper

    return decorator


class AccessManager(_CoreAccessManager):
    """Service-specific AccessManager for contextrouter.

    Thin shim that reads default read/write permissions from contextrouter Config.
    All actual authorization logic lives in ``contextcore.authz.AccessManager``.
    """

    @classmethod
    def from_core_config(cls) -> "AccessManager":
        cfg = get_core_config()
        return cls(
            read_permission=cfg.security.policies.read_permission,
            write_permission=cfg.security.policies.write_permission,
        )
