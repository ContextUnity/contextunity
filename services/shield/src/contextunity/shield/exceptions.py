"""Shield service exception hierarchy.

All exceptions inherit from ``ContextshieldError`` which inherits
from ``ContextUnityError``. Error codes use the ``SHIELD_`` prefix
and are auto-registered via ``@register_error``.
"""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


@register_error("SHIELD_ERROR")
class ContextshieldError(ContextUnityError):
    """Base exception for all Shield service errors."""

    code: str = "SHIELD_ERROR"
    message: str = "Shield error"


@register_error("SHIELD_PKI_ERROR")
class ShieldPKIError(ContextshieldError):
    """PKI operations: key generation, rotation, lookup failures."""

    code: str = "SHIELD_PKI_ERROR"
    message: str = "PKI operation failed"


@register_error("SHIELD_POLICY_ERROR")
class ShieldPolicyError(ContextshieldError):
    """Policy operations: read, update, merge failures."""

    code: str = "SHIELD_POLICY_ERROR"
    message: str = "Policy operation failed"


@register_error("SHIELD_SECRET_BACKEND_ERROR")
class ShieldSecretBackendError(ContextshieldError):
    """Secret backend resolution failures."""

    code: str = "SHIELD_SECRET_BACKEND_ERROR"
    message: str = "Unknown secret backend"


@register_error("SHIELD_VALIDATION_ERROR")
class ShieldValidationError(ContextshieldError):
    """Input validation failures (project_id format, key type, etc.)."""

    code: str = "SHIELD_VALIDATION_ERROR"
    message: str = "Validation error"


@register_error("SHIELD_NOT_FOUND")
class ShieldNotFoundError(ContextshieldError):
    """Resource not found (project, policy, key)."""

    code: str = "SHIELD_NOT_FOUND"
    message: str = "Resource not found"


@register_error("SHIELD_UNAUTHENTICATED")
class ShieldUnauthenticatedError(ContextshieldError):
    """Missing, invalid, expired, or revoked caller credentials."""

    code: str = "SHIELD_UNAUTHENTICATED"
    message: str = "Missing or invalid credentials"


@register_error("SHIELD_UNAVAILABLE")
class ShieldUnavailableError(ContextshieldError):
    """A store that an authorization decision depends on cannot be used."""

    code: str = "SHIELD_UNAVAILABLE"
    message: str = "Shield dependency is unavailable"


__all__ = [
    "ContextshieldError",
    "ShieldPKIError",
    "ShieldPolicyError",
    "ShieldSecretBackendError",
    "ShieldValidationError",
    "ShieldNotFoundError",
    "ShieldUnauthenticatedError",
    "ShieldUnavailableError",
]
