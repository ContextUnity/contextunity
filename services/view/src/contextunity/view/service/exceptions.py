"""Exception hierarchy for contextunity.view.

Service-specific exceptions with stable error codes for gRPC mapping.
All codes use the ``VIEW_`` prefix so the prefix-based fallback in
``core/grpc_errors.py`` maps them to ``grpc.StatusCode.INTERNAL`` by default.

Base class and infrastructure exceptions (ConfigurationError, SecurityError, etc.)
live in ``contextunity.core.exceptions`` — import them directly from there.

Usage::

    from contextunity.view.service.exceptions import (
        ContextviewError,
        ViewValidationError,
    )
    from contextunity.core.exceptions import ConfigurationError
"""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


@register_error("VIEW_ERROR")
class ContextviewError(ContextUnityError):
    """Base exception for contextunity.view.

    Inherits from ContextUnityError so that centralized gRPC error handlers
    in contextunity.core catch view-specific exceptions automatically.
    """

    code: str = "VIEW_ERROR"
    message: str = "View service error"


@register_error("VIEW_VALIDATION_ERROR")
class ViewValidationError(ContextviewError):
    """Input or data validation failed."""

    code: str = "VIEW_VALIDATION_ERROR"
    message: str = "Input or data validation failed"


@register_error("VIEW_NOT_FOUND")
class ViewNotFoundError(ContextviewError):
    """Requested resource not found."""

    code: str = "VIEW_NOT_FOUND"
    message: str = "Requested resource not found"
