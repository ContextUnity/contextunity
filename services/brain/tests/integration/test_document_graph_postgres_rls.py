"""Fail-closed private-reader subject proofs for PostgreSQL RLS callers."""

from __future__ import annotations

import pytest

from contextunity.brain.graph_enrichment import GraphUnavailable
from contextunity.brain.graph_enrichment.reader import CurrentDocumentGraphReader


class _StorageMustNotRun:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def read_current_document_graph(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_id: str,
    ) -> GraphUnavailable:
        self.calls.append((tenant_id, user_id, source_id))
        return GraphUnavailable()


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id", ("", "*", "system"))
async def test_private_reader_rejects_non_concrete_subject_before_postgres_rls(
    user_id: str,
) -> None:
    """A wildcard or system label must never reach tenant_connection()."""
    storage = _StorageMustNotRun()
    result = await CurrentDocumentGraphReader(storage).read(
        tenant_id="tenant-proof",
        user_id=user_id,
        source_id="source-proof",
    )

    assert result == GraphUnavailable()
    assert storage.calls == []
