"""Exception hierarchy for contextunity.forge.lab.

Single-inheritance from ContextForgeLabError. Each exception has:
- ``code``: stable string for ErrorRegistry + gRPC trailing metadata
- ``message``: safe default for client exposure (never leaks internals)
"""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


@register_error("FORGE_LAB_ERROR")
class ContextForgeLabError(ContextUnityError):
    """Base exception for contextunity.forge.lab.

    Inherits from ContextUnityError so that centralized gRPC error handlers
    in contextunity.core catch lab-specific exceptions automatically.
    """

    code: str = "FORGE_LAB_ERROR"
    message: str = "Forge Lab service error"


@register_error("FORGE_LAB_CONNECTOR_ERROR")
class ForgeLabConnectorError(ContextForgeLabError):
    """Brain connectivity failure from Forge Lab."""

    code: str = "FORGE_LAB_CONNECTOR_ERROR"
    message: str = "Brain service connection failed"
