"""Router-owned Brain-read control contracts and runtime."""

from contextunity.core.search_cells import SearchCellsResult

from .contracts import (
    BrainReadAuthority,
    BrainReadCoalescerFullError,
    BrainReadDeadlineExceededError,
    BrainReadDepth,
    BrainReadEvidenceUnavailableError,
    BrainReadQueueFullError,
    BrainReadRequest,
    CellSearchRead,
    MemoryRead,
    MemoryResultSet,
    SynapseRead,
    SynapseResultSet,
    depth_for_limit,
    request_identity,
)
from .control import (
    BrainReadControlPlane,
    BrainReadExecution,
    get_brain_read_control_plane,
    reset_brain_read_control_plane,
)
from .policy import BrainReadPressure, RetrievalDegradationPolicy

__all__ = [
    "BrainReadAuthority",
    "BrainReadCoalescerFullError",
    "BrainReadControlPlane",
    "BrainReadDeadlineExceededError",
    "BrainReadEvidenceUnavailableError",
    "BrainReadExecution",
    "BrainReadPressure",
    "BrainReadQueueFullError",
    "BrainReadRequest",
    "CellSearchRead",
    "SearchCellsResult",
    "BrainReadDepth",
    "MemoryRead",
    "MemoryResultSet",
    "RetrievalDegradationPolicy",
    "SynapseRead",
    "SynapseResultSet",
    "depth_for_limit",
    "get_brain_read_control_plane",
    "request_identity",
    "reset_brain_read_control_plane",
]
