"""Typed attributes shared by Brain gRPC handler mixins."""

from __future__ import annotations

from contextunity.core.sdk.execution_trace_artifacts import ProtectedModelIOSettings

from contextunity.brain.cell_edges import CellEdgeUseCase
from contextunity.brain.consolidation import ConsolidationCoordinator
from contextunity.brain.engrams import EngramCurator
from contextunity.brain.search_cells import SearchCellsUseCase
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.admin_factory import create_admin_ops
from contextunity.brain.storage.contracts import AdminQueryProtocol, BrainStorageProtocol
from contextunity.brain.storage.duckdb_store import DuckDBStore

from .embeddings import Embedder
from .trace_artifact_archive import TraceArtifactArchive
from .trace_artifact_protection import SensitivePayloadProtector


class BrainHandlerBase:
    """Initialized via ``super().__init__`` from ``BrainService`` (last mixin before servicer)."""

    storage: BrainStorageProtocol
    _admin_ops: AdminQueryProtocol
    duckdb: DuckDBStore | None
    embedder: Embedder
    embedding_runtime_available: bool
    search_cells_use_case: SearchCellsUseCase
    cell_edge_use_case: CellEdgeUseCase
    source_lifecycle_use_case: SourceLifecycleUseCase
    engram_curator: EngramCurator
    consolidation_coordinator: ConsolidationCoordinator
    trace_artifact_protector: SensitivePayloadProtector | None
    trace_artifact_archive: TraceArtifactArchive | None
    trace_artifact_settings: ProtectedModelIOSettings

    def __init__(
        self,
        *,
        storage: BrainStorageProtocol,
        duckdb: DuckDBStore | None,
        embedder: Embedder,
        embedding_runtime_available: bool,
        search_cells_use_case: SearchCellsUseCase,
        cell_edge_use_case: CellEdgeUseCase,
        source_lifecycle_use_case: SourceLifecycleUseCase,
        engram_curator: EngramCurator,
        consolidation_coordinator: ConsolidationCoordinator,
        trace_artifact_protector: SensitivePayloadProtector | None = None,
        trace_artifact_archive: TraceArtifactArchive | None = None,
        trace_artifact_settings: ProtectedModelIOSettings | None = None,
    ) -> None:
        self.storage = storage
        self._admin_ops = create_admin_ops(storage)
        self.duckdb = duckdb
        self.embedder = embedder
        self.embedding_runtime_available = embedding_runtime_available
        self.search_cells_use_case = search_cells_use_case
        self.cell_edge_use_case = cell_edge_use_case
        self.source_lifecycle_use_case = source_lifecycle_use_case
        self.engram_curator = engram_curator
        self.consolidation_coordinator = consolidation_coordinator
        self.trace_artifact_protector = trace_artifact_protector
        self.trace_artifact_archive = trace_artifact_archive
        self.trace_artifact_settings = trace_artifact_settings or ProtectedModelIOSettings()
        super().__init__()


__all__ = ["BrainHandlerBase"]
