"""Persistence port for the canonical Cell-source aggregate."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    DeleteCellSourceCommand,
)


class CellSourceStorageProtocol(Protocol):
    """Atomic source transitions and the shared public-read currentness gate."""

    async def get_cell_source_replay(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None: ...

    async def apply_cell_source_command(
        self,
        *,
        command: CellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult: ...

    async def delete_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult: ...

    async def purge_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
        max_dependency_rows: int,
    ) -> CellSourceResult: ...

    async def current_cell_ids(
        self,
        *,
        tenant_id: str,
        cell_ids: Sequence[str],
    ) -> frozenset[str]:
        """Return only standalone or active-current source-managed Cell IDs."""
        ...


__all__ = ["CellSourceStorageProtocol"]
