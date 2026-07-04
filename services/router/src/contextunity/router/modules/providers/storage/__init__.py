"""Storage providers.

Active providers:
- BrainProvider: delegates to contextunity.brain gRPC (primary)
- GCSProvider: Google Cloud Storage read/write
- VertexProvider: Vertex AI Search retrieval

Removed (CP-1, 2026-07-04): a standalone ``PostgresProvider`` used to live here
with its own independent DDL schema duplicating ContextBrain's canonical
`cells`/`cell_edges` tables under a separate, disconnected dataset. It was
never registered with `ComponentFactory` (no manifest/`sink: postgres` path
reached it) and had zero test coverage. Retrieval/storage against Brain's
canonical memory goes through ``BrainProvider`` (gRPC) — Router does not own
a competing durable-memory schema, per the canonical 5-service model.
"""

from __future__ import annotations

from .brain import BrainProvider
from .gcs import GCSProvider
from .vertex import VertexProvider

__all__ = [
    "BrainProvider",
    "GCSProvider",
    "VertexProvider",
]
