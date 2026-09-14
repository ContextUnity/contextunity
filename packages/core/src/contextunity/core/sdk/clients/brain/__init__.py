"""BrainClient - SDK client for contextunity.brain service.

Uses ContextUnit protocol for all gRPC communication.
Composed of modular mixins for different domains.
"""

from __future__ import annotations

from .admin import BrainAdminMixin
from .base import BrainClientBase
from .commerce import CommerceCompatMixin
from .consolidation import ConsolidationMixin
from .embedding import EmbeddingMixin
from .engrams import EngramMixin
from .knowledge import KnowledgeMixin
from .memory import MemoryMixin
from .outcomes import OutcomeObservationMixin
from .synapses import SynapseMixin
from .traces import TraceMixin
from .udb import UdbMixin


class BrainClient(
    BrainAdminMixin,
    CommerceCompatMixin,
    ConsolidationMixin,
    OutcomeObservationMixin,
    KnowledgeMixin,
    EngramMixin,
    EmbeddingMixin,
    MemoryMixin,
    SynapseMixin,
    TraceMixin,
    UdbMixin,
    BrainClientBase,
):
    """Client for interacting with contextunity.brain using ContextUnit protocol.

    Uses gRPC ContextUnit transport with verified token forwarding or local
    service-token signing.

    Example:
        from contextunity.core import SearchScope

        client = BrainClient(host="localhost:50051")
        result = await client.search_cells(
            tenant_id="default",
            query_text="renewable energy breakthrough",
            scope=SearchScope(mode="tenant"),
            limit=5,
        )
        cells = result.require_applied()
    """

    pass


__all__ = ["BrainClient"]
