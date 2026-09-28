"""
PostgreSQL Knowledge Store module.

Generic knowledge storage - NO business logic!
Usage: `from .store import PostgresBrainStore`
"""

from .base import PostgresStoreBase
from .blackboard import BlackboardStoreMixin
from .cell_edges import CellEdgesMixin
from .cells import CellsMixin
from .conversation_history import ConversationHistoryMixin
from .embedding_jobs import EmbeddingJobsMixin
from .engram_operation_receipts import PostgresEngramOperationReceiptsMixin
from .engram_proposals import EngramProposalsMixin
from .engram_resolution import EngramResolutionMixin
from .engram_source_grants import PostgresEngramSourceGrantsMixin
from .engram_transitions import EngramTransitionsMixin
from .engram_views import EngramViewsMixin
from .graph_enrichment import DocumentGraphStorageMixin
from .outcomes import OutcomeObservationsMixin
from .search import SearchMixin
from .source_lifecycle import SourceLifecycleMixin
from .synapses import SynapsesMixin
from .trace_artifacts import TraceArtifactsMixin
from .traces import TracesMixin
from .udb import UdbMixin


class PostgresBrainStore(
    PostgresEngramSourceGrantsMixin,
    PostgresEngramOperationReceiptsMixin,
    EngramResolutionMixin,
    EngramViewsMixin,
    EngramTransitionsMixin,
    EngramProposalsMixin,
    DocumentGraphStorageMixin,
    CellEdgesMixin,
    SourceLifecycleMixin,
    CellsMixin,
    ConversationHistoryMixin,
    TraceArtifactsMixin,
    TracesMixin,
    UdbMixin,
    SearchMixin,
    BlackboardStoreMixin,
    SynapsesMixin,
    OutcomeObservationsMixin,
    EmbeddingJobsMixin,
    PostgresStoreBase,
):
    """PostgreSQL knowledge store with pgvector and ltree support."""

    pass


__all__ = ["PostgresBrainStore"]
