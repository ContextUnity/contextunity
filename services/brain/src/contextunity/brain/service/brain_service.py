"""BrainService - unified gRPC service using ContextUnit protocol.
Composed of modular handler mixins for different domains.
"""

from __future__ import annotations

import grpc
from contextunity.core import brain_pb2_grpc, contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.execution_trace_artifacts import ProtectedModelIOSettings

from ..cell_edges import CellEdgePolicySettings, CellEdgeUseCase
from ..engrams import EngramCurator, EngramPolicySettings
from ..engrams.view import EngramViewPolicySettings
from ..search_cells import build_search_cells_use_case
from ..source_lifecycle import compose_source_lifecycle_use_case
from ..storage.contracts import BrainStorageProtocol
from ..storage.postgres import PostgresBrainStore
from ..udb_application import UdbApplication
from ..udb_reporter import BrainUdbReporter
from .embeddings import Embedder, get_embedder
from .handler_base import BrainHandlerBase
from .handlers import (
    AdminHandlersMixin,
    BlackboardHandlersMixin,
    CellEdgeHandlersMixin,
    CellSearchHandlersMixin,
    CellWriteHandlersMixin,
    EmbeddingHandlersMixin,
    EngramHandlersMixin,
    MemoryHandlersMixin,
    OutcomeObservationHandlersMixin,
    RetrieveContextHandlersMixin,
    SynapseHandlersMixin,
    TraceHandlersMixin,
    UdbHandlersMixin,
)
from .read_bulkhead import get_brain_read_bulkhead
from .trace_artifact_archive import TraceArtifactArchive
from .trace_artifact_protection import SensitivePayloadProtector

logger = get_contextunit_logger(__name__)


class BrainService(
    RetrieveContextHandlersMixin,
    CellSearchHandlersMixin,
    CellWriteHandlersMixin,
    CellEdgeHandlersMixin,
    EngramHandlersMixin,
    EmbeddingHandlersMixin,
    MemoryHandlersMixin,
    TraceHandlersMixin,
    UdbHandlersMixin,
    BlackboardHandlersMixin,
    SynapseHandlersMixin,
    OutcomeObservationHandlersMixin,
    AdminHandlersMixin,
    BrainHandlerBase,
    brain_pb2_grpc.BrainServiceServicer,
):
    """Unified implementation of the Brain gRPC service using ContextUnit.

    Composed of modular handler mixins:
    - CellSearchHandlersMixin: canonical ranked BrainCell retrieval
    - CellWriteHandlersMixin: canonical cells and explicit document ingestion
    - CellEdgeHandlersMixin: canonical v1 create, revise, and traversal RPCs
    - EmbeddingHandlersMixin: durable cell embedding jobs and status
    - MemoryHandlersMixin: Conversation History and retention
    - TraceHandlersMixin: agent execution traces
    - CommerceHandlersMixin: verifications
    - BlackboardHandlersMixin: blackboard read/write (Flat Memory)
    - SynapseHandlersMixin: BrainSynapse record/query/update-Q (Flat Memory Phase B)
    - AdminHandlersMixin: cross-tenant admin observability (WS-8)
    """

    def __init__(
        self,
        storage: BrainStorageProtocol | None = None,
        embedder: Embedder | None = None,
        embedding_runtime_available: bool = True,
        trace_artifact_protector: SensitivePayloadProtector | None = None,
        trace_artifact_archive: TraceArtifactArchive | None = None,
        trace_artifact_settings: ProtectedModelIOSettings | None = None,
    ) -> None:
        """Initialize BrainService with one resolved SearchCells use case."""
        from contextunity.brain.core import get_core_config

        config = get_core_config()
        resolved_storage = storage
        if resolved_storage is None:
            dsn = config.postgres.dsn
            if not dsn:
                raise ConfigurationError(
                    "POSTGRES_DSN must be set. "
                    "Example: postgresql://brain:brain_dev@localhost:5433/brain"
                )
            resolved_storage = PostgresBrainStore(
                dsn=dsn,
                schema=config.schema_name,
            )
        resolved_embedder = embedder or get_embedder(config)
        cell_edge_use_case = CellEdgeUseCase(
            storage=resolved_storage,
            settings=CellEdgePolicySettings(
                enabled=config.cell_edges.enabled,
                allowed_relations=tuple(config.cell_edges.allowed_relations),
                max_batch_size=config.cell_edges.max_batch_size,
                max_hops=config.cell_edges.max_hops,
                max_entrypoints=config.cell_edges.max_entrypoints,
                max_results=config.cell_edges.max_results,
                max_evidence_refs=config.cell_edges.max_evidence_refs,
            ),
        )
        udb_reporter = BrainUdbReporter(
            application=UdbApplication(storage=resolved_storage, enabled=config.udb.enabled)
        )
        engram_curator = EngramCurator(
            storage=resolved_storage,
            settings=EngramPolicySettings(
                enabled=config.engrams.enabled,
                policy_version=config.engrams.policy_version,
            ),
            view_settings=EngramViewPolicySettings(
                enabled=config.engram_view.enabled,
                max_index_bytes=config.engram_view.max_index_bytes,
                max_sections=config.engram_view.max_sections,
                max_fidelity_delta=config.engram_view.max_fidelity_delta,
            ),
            reporter=udb_reporter,
        )
        super().__init__(
            storage=resolved_storage,
            embedder=resolved_embedder,
            embedding_runtime_available=embedding_runtime_available,
            search_cells_use_case=build_search_cells_use_case(
                storage=resolved_storage,
                embedder=resolved_embedder,
                bulkhead=get_brain_read_bulkhead(),
                config=config,
                embedding_runtime_available=embedding_runtime_available,
            ),
            cell_edge_use_case=cell_edge_use_case,
            source_lifecycle_use_case=compose_source_lifecycle_use_case(resolved_storage),
            engram_curator=engram_curator,
            trace_artifact_protector=trace_artifact_protector,
            trace_artifact_archive=trace_artifact_archive,
            trace_artifact_settings=trace_artifact_settings or config.trace_artifacts,
        )

    async def MatchDuckDB(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Retired commerce matching RPC."""
        await context.abort(
            grpc.StatusCode.UNIMPLEMENTED, "MatchDuckDB is retired from Brain service."
        )
        return contextunit_pb2.ContextUnit()


__all__ = ["BrainService"]
