"""Canonical storage protocol for Brain backends.

Defines the handler-facing contract that both PostgresBrainStore and
SqliteBrainStore must satisfy. Derived from actual ``self.storage.*``
calls in ``services/brain/src/contextunity/brain/service/handlers/``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable
from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeEvidenceRef,
    CellEdgeProjection,
    CellEdgeRevisionRef,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.storage.protocols.admin import AdminQueryProtocol
from contextunity.brain.storage.protocols.cells import BrainCellStorageProtocol
from contextunity.brain.storage.protocols.connection import TenantConnection
from contextunity.brain.storage.protocols.consolidation import (
    ConsolidationAdmissionStorageProtocol,
    ConsolidationRunStorageProtocol,
)
from contextunity.brain.storage.protocols.engrams import EngramStorageProtocol
from contextunity.brain.storage.protocols.knowledge import KnowledgeStorageProtocol
from contextunity.brain.storage.protocols.lifecycle import LifecycleStorageProtocol
from contextunity.brain.storage.protocols.memory import MemoryStorageProtocol
from contextunity.brain.storage.protocols.source_lifecycle import CellSourceStorageProtocol
from contextunity.brain.storage.protocols.udb import UdbStorageProtocol

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_contracts import PreparedDocumentGraphCellEdgeCommand
    from contextunity.brain.graph_enrichment._models import DerivedDocumentGraphCellReceipt
    from contextunity.brain.search_cells import AuthorizedSearchScope


@runtime_checkable
class BrainStorageProtocol(
    BrainCellStorageProtocol,
    EngramStorageProtocol,
    ConsolidationAdmissionStorageProtocol,
    ConsolidationRunStorageProtocol,
    CellSourceStorageProtocol,
    LifecycleStorageProtocol,
    KnowledgeStorageProtocol,
    MemoryStorageProtocol,
    UdbStorageProtocol,
    Protocol,
):
    """Minimum storage interface consumed by Brain gRPC handlers.

    Handler mixins add their consumed methods here as their RPC verticals land.
    Backends that do not support an operation must raise a typed error
    (e.g. ``UnsupportedLocalModeError``), never return silent empty success.
    """

    async def validate_cell_edge_evidence(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
    ) -> bool: ...

    async def validate_cell_edge_endpoints(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        endpoint_pairs: tuple[tuple[UUID, UUID], ...],
    ) -> tuple[bool, ...]: ...

    async def validate_cell_edge_revision_targets(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        edge_ids: tuple[UUID, ...],
    ) -> tuple[bool, ...]: ...

    async def get_cell_edge_revision(
        self,
        *,
        tenant_id: str,
        user_id: str,
        reference: CellEdgeRevisionRef,
        project_id: str | None = None,
        scope: SearchScope | None = None,
    ) -> CellEdgeProjection | None: ...

    async def create_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult: ...

    async def create_prepared_document_graph_cell_edges_in_transaction(
        self,
        *,
        transaction: object,
        prepared: "PreparedDocumentGraphCellEdgeCommand",
        receipt: "DerivedDocumentGraphCellReceipt",
    ) -> CellEdgeBatchResult: ...

    async def revise_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: ReviseCellEdgesInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellEdgeBatchResult: ...

    async def traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal: ...


__all__ = [
    "AdminQueryProtocol",
    "BrainStorageProtocol",
    "TenantConnection",
    "UdbStorageProtocol",
]
