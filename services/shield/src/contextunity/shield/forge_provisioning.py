"""Shield provisioning constants for ContextForge (contextforge project)."""

from __future__ import annotations

FORGE_PROJECT_ID: str = "contextforge"

# Default policy for Forge Mode + Lab doc tools (attenuated further at runtime).
FORGE_DEFAULT_PERMISSIONS: tuple[str, ...] = (
    "brain:read",
    "brain:write",
    "trace:read",
    "memory:read",
    "memory:write",
    "admin:read",
    "admin:write",
)

__all__ = ["FORGE_PROJECT_ID", "FORGE_DEFAULT_PERMISSIONS"]
