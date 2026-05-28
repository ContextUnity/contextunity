"""Exception hierarchy for contextunity.workshop.

Single-inheritance from ContextworkshopError. Each exception has:
- ``code``: stable string for ErrorRegistry + gRPC trailing metadata
- ``message``: safe default for client exposure (never leaks internals)
"""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


@register_error("WORKSHOP_ERROR")
class ContextworkshopError(ContextUnityError):
    """Base exception for contextunity.workshop.

    Inherits from ContextUnityError so that centralized gRPC error handlers
    in contextunity.core catch workshop-specific exceptions automatically.
    """

    code: str = "WORKSHOP_ERROR"
    message: str = "Workshop service error"


@register_error("WORKSHOP_CONNECTOR_ERROR")
class WorkshopConnectorError(ContextworkshopError):
    """Brain connectivity failure from Workshop."""

    code: str = "WORKSHOP_CONNECTOR_ERROR"
    message: str = "Brain service connection failed"
