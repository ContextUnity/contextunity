"""Private, non-oracular reader for current derived document graphs."""

from __future__ import annotations

import asyncio

from contextunity.brain.storage.protocols.document_graph import DocumentGraphReaderStoragePort

from ._models import CurrentDerivedDocumentGraph
from .errors import GraphUnavailable


class CurrentDocumentGraphReader:
    """Expose only a storage-authorized current graph to private Brain callers."""

    def __init__(self, storage: DocumentGraphReaderStoragePort) -> None:
        self._storage = storage

    async def read(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> CurrentDerivedDocumentGraph | GraphUnavailable:
        """Return the exact current graph or a non-oracular unavailable result."""
        normalized_user_id = user_id.strip()
        if (
            not tenant_id
            or not source_id
            or not normalized_user_id
            or normalized_user_id != user_id
            or "*" in normalized_user_id
            or normalized_user_id.casefold() == "system"
            or normalized_user_id.casefold().startswith("system:")
        ):
            return GraphUnavailable()
        try:
            return await self._storage.read_current_document_graph(
                tenant_id=tenant_id,
                user_id=user_id,
                source_id=source_id,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            return GraphUnavailable()


__all__ = ["CurrentDocumentGraphReader"]
