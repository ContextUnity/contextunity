from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

import pytest
from contextunity.core.cell_source import CellSourceCommand, CellSourceResult
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from contextunity.forge.documentation.refresh import ingest_discovered_document
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(root: Path) -> LocalWorkspace:
    return LocalWorkspace(
        root=root,
        workspace_root=root,
        cache_dir=root / ".cache",
        workspace_id="workspace-docs",
    )


def _metadata(
    *, source_path: str, record_key: str, revision: str = "revision-1", ordinal: int = 0
) -> JsonDict:
    return {
        "kind": "documentation",
        "source_path": source_path,
        "symbol": "Section",
        "doc_type": "markdown",
        "source_family": "documentation",
        "source_key": source_path,
        "source_id": "source-id",
        "source_revision_id": revision,
        "source_record_key": record_key,
        "source_record_ordinal": ordinal,
        "normalization_profile_id": "documentation-symbols",
        "normalization_profile_version": "1.0.0",
    }


@pytest.mark.asyncio
async def test_search_docs_projects_only_current_canonical_workspace_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    current = SearchCell(
        id="cell-current",
        tenant_id="_doc",
        cell_kind="documentation",
        content="Current canonical content",
        score=0.9,
        source_type="documentation",
        metadata=_metadata(source_path="docs/current.md", record_key="markdown:1"),
    )

    class Brain:
        async def get_embedding_capability(self, **_kwargs: object) -> ContextUnitPayload:
            return {"status": "ready"}

        async def search_cells(self, **kwargs: object) -> SearchCellsResult:
            assert kwargs["tenant_id"] == "_doc"
            assert kwargs["cell_kinds"] == ("documentation",)
            assert kwargs["scope"] == SearchScope(mode="exact", path="workspace.workspace_docs")
            assert kwargs["metadata_filter"] == SearchCellsMetadataFilter()
            return SearchCellsResult(
                cells=(current,),
                summary=SearchCellsSummary(
                    decision="applied",
                    effective_scope=SearchScope(mode="tenant"),
                ),
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)

    result = await docs.search_docs("canonical", limit=10)

    assert result.result_count == 1
    assert result.ranking_mode == "semantic"
    assert result.degraded_reason is None
    assert result.items[0].source_path == "docs/current.md"
    assert result.items[0].record_key == "markdown:1"
    assert result.items[0].revision_id == "revision-1"


@pytest.mark.asyncio
async def test_degraded_search_uses_canonical_brain_lexical_query_and_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    rows: list[ContextUnitPayload] = [
        {
            "cell_kind": "documentation",
            "source_type": "documentation",
            "content": "needle",
            "metadata": _metadata(
                source_path=f"docs/{index}.md",
                record_key=f"markdown:{index}",
                ordinal=0,
            ),
        }
        for index in range(11)
    ]

    class Brain:
        async def get_embedding_capability(self, **_kwargs: object) -> ContextUnitPayload:
            return {"status": "unavailable", "reason_code": "embedding_runtime_unavailable"}

        async def search_cells(self, **_kwargs: object) -> SearchCellsResult:
            raise AssertionError("degraded search must not invoke semantic SearchCells")

        async def query_cells(self, **kwargs: object) -> list[ContextUnitPayload]:
            assert kwargs["query_text"] == "needle"
            assert kwargs["scope_path"] == "workspace.workspace_docs"
            assert kwargs["offset"] == 0
            assert kwargs["limit"] == 11
            return rows

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)

    result = await docs.search_docs("needle", limit=10)

    assert result.ranking_mode == "lexical"
    assert result.degraded_reason == "embedding_runtime_unavailable"
    assert len(result.items) == 10
    assert result.truncated is True


@pytest.mark.asyncio
async def test_search_docs_projects_late_provider_degradation_from_brain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    current = SearchCell(
        id="cell-current",
        tenant_id="_doc",
        cell_kind="documentation",
        content="Current canonical content",
        score=0.0,
        source_type="documentation",
        metadata=_metadata(source_path="docs/current.md", record_key="markdown:1"),
    )

    class Brain:
        async def get_embedding_capability(self, **_kwargs: object) -> ContextUnitPayload:
            return {"status": "ready"}

        async def search_cells(self, **_kwargs: object) -> SearchCellsResult:
            return SearchCellsResult(
                cells=(current,),
                summary=SearchCellsSummary(
                    decision="applied",
                    effective_scope=SearchScope(mode="exact", path="workspace.workspace_docs"),
                    ranking_mode="lexical",
                    degraded_reason="embedding_provider_unavailable",
                ),
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)

    result = await docs.search_docs("canonical", limit=10)

    assert result.result_count == 1
    assert result.ranking_mode == "lexical"
    assert result.degraded_reason == "embedding_provider_unavailable"


@pytest.mark.asyncio
async def test_get_doc_uses_exact_source_key_and_revision_bounded_pagination(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    rows: list[ContextUnitPayload] = [
        {
            "cell_kind": "documentation",
            "source_type": "documentation",
            "content": f"Record {index}",
            "metadata": _metadata(
                source_path="docs/current.md",
                record_key=f"markdown:{index}",
                ordinal=index - 1,
            ),
        }
        for index in range(1, 4)
    ]

    class Brain:
        async def query_cells(self, **kwargs: object) -> list[ContextUnitPayload]:
            assert kwargs["scope_path"] == "workspace.workspace_docs"
            assert kwargs["metadata_filter"] == {"source_key": "docs/current.md"}
            assert kwargs["offset"] == 0
            assert kwargs["limit"] == 3
            return rows

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)

    result = await docs.get_doc("docs/current.md", limit=2)

    assert result.record_count == 2
    assert result.next_offset == 2
    assert result.truncated is True
    assert [record.record_key for record in result.records] == ["markdown:1", "markdown:2"]
    assert [record.ordinal for record in result.records] == [0, 1]


@pytest.mark.asyncio
async def test_get_doc_rejects_mixed_revisions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    first: ContextUnitPayload = {
        "cell_kind": "documentation",
        "source_type": "documentation",
        "content": "First",
        "metadata": _metadata(source_path="docs/current.md", record_key="markdown:1"),
    }
    second: ContextUnitPayload = {
        "cell_kind": "documentation",
        "source_type": "documentation",
        "content": "Second",
        "metadata": _metadata(
            source_path="docs/current.md",
            record_key="markdown:2",
            revision="revision-2",
            ordinal=1,
        ),
    }

    class Brain:
        async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
            return [first, second]

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)

    with pytest.raises(ValueError, match="mixes source revisions"):
        await docs.get_doc("docs/current.md", limit=2)


@pytest.mark.asyncio
async def test_get_doc_byte_bounds_page_and_advances_to_first_omitted_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    rows: list[ContextUnitPayload] = [
        {
            "cell_kind": "documentation",
            "source_type": "documentation",
            "content": f"Record {index}: " + ("x" * 240),
            "metadata": _metadata(
                source_path="docs/current.md",
                record_key=f"markdown:{index}",
                ordinal=index,
            ),
        }
        for index in range(3)
    ]

    class Brain:
        async def query_cells(self, **kwargs: object) -> list[ContextUnitPayload]:
            assert kwargs["limit"] == 4
            return rows

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)
    monkeypatch.setattr(docs, "_MAX_RESPONSE_BYTES", 750)

    result = await docs.get_doc("docs/current.md", limit=3)

    assert result.record_count == 1
    assert result.truncated is True
    assert result.next_offset == 1
    assert len(result.model_dump_json().encode()) <= 750


@pytest.mark.asyncio
async def test_get_doc_rejects_oversized_unicode_record_without_consuming_ordinal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    row: ContextUnitPayload = {
        "cell_kind": "documentation",
        "source_type": "documentation",
        "content": "\U0001f980 " * 300,
        "metadata": _metadata(source_path="docs/current.md", record_key="markdown:0"),
    }

    class Brain:
        async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
            return [row]

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain, None]:
        yield Brain()

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)
    monkeypatch.setattr(docs, "_MAX_RESPONSE_BYTES", 750)

    with pytest.raises(ValueError, match="record exceeds the response byte budget"):
        await docs.get_doc("docs/current.md", limit=1)


@pytest.mark.asyncio
async def test_canonical_sqlite_document_metadata_round_trips_through_docs_readers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Project metadata emitted by the Brain SQLite lifecycle, not a hand-written fixture."""
    from contextunity.brain.storage.sqlite.store import SqliteBrainStore

    from contextunity.forge.lab.mcp.tools import docs

    source_path = "docs/guide.md"
    source = tmp_path / source_path
    source.parent.mkdir()
    source.write_text("# Guide\nCanonical metadata.\n\n## Use\nRound trip.\n", encoding="utf-8")
    raw = source.read_bytes()
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))

    class Bridge:
        async def get_embedding_capability(self, **_kwargs: object) -> ContextUnitPayload:
            return {"status": "unavailable", "reason_code": "embedding_disabled"}

        async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
            return await store.apply_cell_source_command(
                command=command,
                producer_source_type="documentation",
            )

        async def search_cells(self, **kwargs: object) -> SearchCellsResult:
            raise AssertionError("degraded search must not invoke semantic SearchCells")

        async def query_cells(self, **kwargs: object) -> list[ContextUnitPayload]:
            metadata_filter = kwargs.get("metadata_filter", {})
            offset = kwargs["offset"]
            limit = kwargs["limit"]
            assert is_json_dict(metadata_filter)
            assert isinstance(offset, int)
            assert isinstance(limit, int)
            rows = await store.query_cells(
                tenant_id="_doc",
                query_text=kwargs.get("query_text"),
                cell_kind="documentation",
                source_type="documentation",
                scope_path=kwargs.get("scope_path"),
                metadata_filter=metadata_filter,
                offset=offset,
                limit=limit,
            )
            return [cast(ContextUnitPayload, row) for row in rows]

    bridge = Bridge()
    result = await ingest_discovered_document(
        doc={
            "service": "contextunity",
            "source_group": "contextunity.docs",
            "rel_path": source_path,
            "path": str(source),
        },
        brain=bridge,
        tenant="_doc",
        workspace_id="workspace-docs",
        workspace_root=tmp_path,
        max_file_bytes=1024,
        input_revision=hashlib.sha256(raw).hexdigest(),
        operation_id=uuid.UUID("33333333-3333-4333-8333-333333333333"),
        expected_revision_id=None,
        reactivate_deleted=False,
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Bridge, None]:
        yield bridge

    monkeypatch.setattr(docs, "_workspace", lambda: _workspace(tmp_path))
    monkeypatch.setattr(docs, "_open_brain", open_brain)

    search = await docs.search_docs("Canonical")
    document = await docs.get_doc(source_path)

    assert search.items[0].source_path == source_path
    assert search.ranking_mode == "lexical"
    assert search.degraded_reason == "embedding_disabled"
    assert search.items[0].record_key == "markdown:1"
    assert search.items[0].label == "Introduction"
    assert search.items[0].revision_id == str(result.revision_id)
    assert document.source_path == source_path
    assert document.revision_id == str(result.revision_id)
    assert [(record.ordinal, record.record_key, record.label) for record in document.records] == [
        (0, "markdown:1", "Introduction"),
        (1, "markdown:2", "Use"),
    ]
