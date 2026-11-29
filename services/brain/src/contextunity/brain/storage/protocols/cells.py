"""Canonical BrainCell persistence protocol."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from contextunity.core.cell_source import CellSourceSubject
from contextunity.core.search_cells import CellKind, CellVisibility, SearchScope
from contextunity.core.types import JsonDict


@dataclass(frozen=True, slots=True, kw_only=True)
class CellUpsertInput:
    """One canonical BrainCell write within a tenant-scoped batch."""

    cell_kind: CellKind
    content: str
    metadata: JsonDict | None = None
    cell_id: str | None = None
    user_id: str | None = None
    scope_path: str | None = None
    content_hash: str | None = None
    source_type: str | None = None
    source_ref: str | None = None
    confidence: float = 0.5
    visibility: CellVisibility = "tenant"


class BrainCellStorageProtocol(Protocol):
    """Canonical BrainCell persistence surface shared by service and admin stores."""

    async def upsert_cell(
        self,
        *,
        tenant_id: str,
        cell_kind: CellKind,
        content: str,
        metadata: JsonDict | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str | None = None,
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: CellVisibility = "tenant",
    ) -> JsonDict:
        """Upsert a canonical BrainCell (idempotent on content_hash when supplied)."""
        ...

    async def upsert_cells(
        self,
        *,
        tenant_id: str,
        cells: Sequence[CellUpsertInput],
    ) -> list[JsonDict]:
        """Atomically upsert canonical BrainCells for one tenant."""
        ...

    async def query_cells(
        self,
        *,
        tenant_id: str,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        offset: int = 0,
        user_id: str | None = None,
        subject: CellSourceSubject | None = None,
    ) -> list[JsonDict]:
        """Query BrainCells with optional filters."""
        ...

    async def get_cell(
        self,
        *,
        tenant_id: str,
        cell_id: str,
        user_id: str | None = None,
        project_id: str | None = None,
        scope: SearchScope | None = None,
    ) -> JsonDict | None:
        """Retrieve one tenant-owned BrainCell by ID."""
        ...
