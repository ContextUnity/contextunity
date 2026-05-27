"""Shield service exception hierarchy.

All exceptions inherit from ``ContextshieldError`` which inherits
from ``ContextUnityError``. Error codes use the ``SHIELD_`` prefix
and are auto-registered via ``@register_error``.
"""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


class ContextshieldError(ContextUnityError):
    """Base exception for all Shield service errors."""

    def __init__(self, message: str = "Shield error", *, code: str = "SHIELD_ERROR") -> None:
        super().__init__(message=message, code=code)


@register_error("SHIELD_PKI_ERROR")
class ShieldPKIError(ContextshieldError):
    """PKI operations: key generation, rotation, lookup failures."""

    def __init__(self, message: str = "PKI operation failed") -> None:
        super().__init__(message=message, code="SHIELD_PKI_ERROR")


@register_error("SHIELD_POLICY_ERROR")
class ShieldPolicyError(ContextshieldError):
    """Policy operations: read, update, merge failures."""

    def __init__(self, message: str = "Policy operation failed") -> None:
        super().__init__(message=message, code="SHIELD_POLICY_ERROR")


@register_error("SHIELD_SECRET_BACKEND_ERROR")
class ShieldSecretBackendError(ContextshieldError):
    """Secret backend resolution failures."""

    def __init__(self, message: str = "Unknown secret backend") -> None:
        super().__init__(message=message, code="SHIELD_SECRET_BACKEND_ERROR")


@register_error("SHIELD_VALIDATION_ERROR")
class ShieldValidationError(ContextshieldError):
    """Input validation failures (project_id format, key type, etc.)."""

    def __init__(self, message: str = "Validation error") -> None:
        super().__init__(message=message, code="SHIELD_VALIDATION_ERROR")


@register_error("SHIELD_NOT_FOUND")
class ShieldNotFoundError(ContextshieldError):
    """Resource not found (project, policy, key)."""

    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(message=message, code="SHIELD_NOT_FOUND")


@register_error("SHIELD_TLS_ERROR")
class ShieldTLSError(ContextshieldError):
    """TLS configuration errors."""

    def __init__(self, message: str = "TLS configuration error") -> None:
        super().__init__(message=message, code="SHIELD_TLS_ERROR")


__all__ = [
    "ContextshieldError",
    "ShieldPKIError",
    "ShieldPolicyError",
    "ShieldSecretBackendError",
    "ShieldValidationError",
    "ShieldNotFoundError",
    "ShieldTLSError",
]
