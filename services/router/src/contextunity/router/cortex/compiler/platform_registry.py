"""PlatformToolRegistry — typed dispatch for internal service tools.

Maps tool_binding strings to (executor, config_schema, required_scopes).
Used by make_platform_node() to dispatch compiled graph nodes to real
Brain/Shield/Zero/Worker gRPC calls.

Security by Construction:
- Every tool declares required token scopes at registration time
- Scope check runs BEFORE tool execution — fail-closed
- Config validated via Pydantic schema at registration time
- Unknown bindings raise PlatformServiceError
- Duplicate registrations are rejected
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Coroutine

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from pydantic import BaseModel, ValidationError

logger = get_contextunit_logger(__name__)

# Known service prefixes for routing validation
_KNOWN_PREFIXES = ("brain_", "shield_", "zero_", "worker_", "language_", "router_")


@dataclass(frozen=True)
class ToolRegistration:
    """Immutable record of a registered platform tool."""

    binding: str
    executor: Callable[..., Coroutine[Any, Any, dict[str, Any]]]
    config_schema: type[BaseModel]
    required_scopes: list[str]
    service_prefix: str


class PlatformToolRegistry:
    """Registry for platform service tools.

    Thread-safe for reads after initialization. Tools are registered
    at import time (service startup), then only read during execution.
    """

    def __init__(self) -> None:
        self._tools: dict[str, ToolRegistration] = {}

    def register(
        self,
        binding: str,
        executor: Callable[..., Coroutine[Any, Any, dict[str, Any]]],
        config_schema: type[BaseModel],
        required_scopes: list[str],
    ) -> None:
        """Register a platform tool.

        Args:
            binding: Tool binding name (e.g. 'brain_search').
            executor: Async function(state, config) -> dict.
            config_schema: Pydantic model for config validation.
            required_scopes: Token scopes required to execute.

        Raises:
            PlatformServiceError: If binding already registered or prefix unknown.
        """
        if binding in self._tools:
            raise PlatformServiceError(
                message=f"Platform tool '{binding}' is already registered.",
                tool_binding=binding,
            )

        # Extract service prefix
        service_prefix = None
        for prefix in _KNOWN_PREFIXES:
            if binding.startswith(prefix):
                service_prefix = prefix.rstrip("_")
                break

        if service_prefix is None:
            raise PlatformServiceError(
                message=(
                    f"Unknown service prefix in tool binding '{binding}'. "
                    f"Expected prefixes: {sorted(_KNOWN_PREFIXES)}"
                ),
                tool_binding=binding,
            )

        self._tools[binding] = ToolRegistration(
            binding=binding,
            executor=executor,
            config_schema=config_schema,
            required_scopes=required_scopes,
            service_prefix=service_prefix,
        )

        logger.info(
            "Registered platform tool: %s (service: %s, scopes: %s)",
            binding,
            service_prefix,
            required_scopes,
        )

    def get(self, binding: str) -> ToolRegistration:
        """Get a registered tool by binding name.

        Raises:
            PlatformServiceError: If binding is not registered.
        """
        if binding not in self._tools:
            raise PlatformServiceError(
                message=(
                    f"Platform tool '{binding}' is not registered. "
                    f"Available tools: {sorted(self._tools.keys())}"
                ),
                tool_binding=binding,
            )
        return self._tools[binding]

    def list_bindings(self) -> list[str]:
        """Return all registered tool binding names."""
        return sorted(self._tools.keys())

    def validate_config(self, binding: str, config_dict: dict[str, Any]) -> BaseModel:
        """Validate config against the tool's Pydantic schema.

        Returns:
            Validated Pydantic model instance.

        Raises:
            PlatformServiceError: If config validation fails.
        """
        registration = self.get(binding)
        try:
            return registration.config_schema(**config_dict)
        except ValidationError as e:
            raise PlatformServiceError(
                message=f"Platform tool '{binding}' config validation failed",
                tool_binding=binding,
            ) from e

    def check_scopes(self, binding: str, token: Any) -> None:
        """Verify token has required scopes for this tool.

        Raises:
            SecurityError: If token is missing or lacks required scopes.
        """
        registration = self.get(binding)

        if token is None:
            raise SecurityError(
                message=(f"Platform tool '{binding}' requires a valid token. No token provided."),
                tool_binding=binding,
            )

        token_perms = getattr(token, "permissions", []) or []

        for scope in registration.required_scopes:
            allowed = scope in token_perms
            has_permission = getattr(token, "has_permission", None)
            if not allowed and callable(has_permission):
                permission_result = has_permission(scope)
                # ContextToken.has_permission returns bool and supports wildcards.
                # Ignore mock-like non-bool return values so tests cannot pass by accident.
                allowed = permission_result if isinstance(permission_result, bool) else False
            if not allowed:
                raise SecurityError(
                    message=(
                        f"Platform tool '{binding}' requires scope '{scope}'. "
                        f"Token has: {token_perms}"
                    ),
                    tool_binding=binding,
                    required_scope=scope,
                )

    def has(self, binding: str) -> bool:
        """Check if a binding is registered."""
        return binding in self._tools


# Module-level singleton
platform_registry = PlatformToolRegistry()

__all__ = ["PlatformToolRegistry", "ToolRegistration", "platform_registry"]
