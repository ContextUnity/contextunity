"""BrainService - unified gRPC service using ContextUnit protocol.
Composed of modular handler mixins for different domains.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import brain_pb2_grpc, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError

from ..storage.duckdb_store import DuckDBStore
from ..storage.postgres import PostgresKnowledgeStore
from .embedders import get_embedder
from .handlers import (
    BlackboardHandlersMixin,
    CommerceHandlersMixin,
    KnowledgeHandlersMixin,
    MemoryHandlersMixin,
    TaxonomyHandlersMixin,
    TraceHandlersMixin,
)

logger = get_contextunit_logger(__name__)


class BrainService(
    KnowledgeHandlersMixin,
    MemoryHandlersMixin,
    TraceHandlersMixin,
    TaxonomyHandlersMixin,
    CommerceHandlersMixin,
    BlackboardHandlersMixin,
    brain_pb2_grpc.BrainServiceServicer,
):
    """Unified implementation of the Brain gRPC service using ContextUnit.

    Composed of modular handler mixins:
    - KnowledgeHandlersMixin: search, upsert, KG operations
    - MemoryHandlersMixin: episodes, facts
    - TraceHandlersMixin: agent execution traces
    - TaxonomyHandlersMixin: taxonomy CRUD
    - CommerceHandlersMixin: verifications
    - BlackboardHandlersMixin: blackboard read/write (Flat Memory)
    """

    storage: Any
    duckdb: Any
    embedder: Any

    def __init__(self, storage: Any = None, duckdb: Any = None, embedder: Any = None):
        """Initialize a new instance of BrainService.

        Args:
            storage (Any): The storage parameter.
            duckdb (Any): The duckdb parameter.
            embedder (Any): The embedder parameter.

        Raises:
            RuntimeError: If a validation error occurs.
        """
        if storage is not None:
            self.storage = storage
            self.duckdb = duckdb
            self.embedder = embedder or get_embedder()
            return

        from contextunity.brain.core import get_core_config

        config = get_core_config()
        dsn = config.postgres.dsn
        if not dsn:
            raise ConfigurationError(
                "POSTGRES_DSN must be set. "
                "Example: postgresql://brain:brain_dev@localhost:5433/brain"
            )
        self.storage = PostgresKnowledgeStore(
            dsn=dsn,
            schema=config.schema_name,
        )
        self.duckdb = DuckDBStore()
        self.embedder = get_embedder(config)


__all__ = ["BrainService"]
