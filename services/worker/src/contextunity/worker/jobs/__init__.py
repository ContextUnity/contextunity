"""Worker background job definitions."""

from __future__ import annotations

from contextunity.worker.core.registry import WorkerRegistry

from .embedding_enrichment import register_all as register_embedding_enrichment
from .memory_synthesis import register_all as register_memory_synthesis


def register_all(registry: WorkerRegistry) -> None:
    """Register the built-in memory-synthesis and embedding-enrichment modules."""
    register_memory_synthesis(registry)
    register_embedding_enrichment(registry)


__all__: list[str] = ["register_all"]
