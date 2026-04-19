from __future__ import annotations

from .orchestrator import register_all as register_orchestrator


def register_all(registry):
    """Register all job workflows and activities into the worker registry."""
    register_orchestrator(registry)


__all__: list[str] = ["register_all"]
