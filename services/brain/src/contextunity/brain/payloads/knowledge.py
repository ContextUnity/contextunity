"""Payloads for Brain knowledge and canonical cell operations."""

from contextunity.core.cell_source import CellSourceSubject
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import CellKind, CellVisibility, ScopePath
from contextunity.core.types import JsonDict
from pydantic import Field

# Phase 3 standalone BrainCell payloads remain separate from the Core-owned
# canonical source lifecycle contract.


class UpsertCellPayload(StrictPayloadModel):
    """Payload for UpsertCell RPC (canonical over cells table)."""

    tenant_id: str | None = None
    cell_id: str | None = None
    user_id: str | None = None
    cell_kind: CellKind
    content: str
    metadata: JsonDict = Field(default_factory=dict)
    scope_path: ScopePath | None = None
    content_hash: str | None = None
    source_type: str | None = None
    source_ref: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visibility: CellVisibility = "tenant"


class QueryCellsPayload(StrictPayloadModel):
    """Payload for QueryCells RPC."""

    tenant_id: str | None = None
    user_id: str | None = None
    subject: CellSourceSubject | None = None
    query_text: str | None = None
    cell_kind: str | None = None
    source_type: str | None = None
    scope_path: ScopePath | None = None
    metadata_filter: JsonDict = Field(default_factory=dict)
    limit: int = Field(default=10, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=1_000_000)


class GetCellPayload(StrictPayloadModel):
    """Payload for GetCell RPC."""

    tenant_id: str | None = None
    user_id: str | None = None
    cell_id: str
