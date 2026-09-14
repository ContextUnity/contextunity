"""Worker background job definitions and orchestrators."""

from __future__ import annotations

from contextunity.worker.core.registry import WorkerRegistry

from .consolidation import register_all as register_consolidation
from .embedding_enrichment import register_all as register_embedding_enrichment
from .memory_synthesis import register_all as register_memory_synthesis
from .orchestrator import register_all as register_orchestrator


def register_all(registry: WorkerRegistry) -> None:
    """Register all job workflows and activities into the worker registry."""
    register_orchestrator(registry)
    register_memory_synthesis(registry)
    register_embedding_enrichment(registry)
    register_consolidation(registry)


__all__: list[str] = ["register_all"]
