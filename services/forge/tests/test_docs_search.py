"""Documentation MCP semantic-search contract tests."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.types import ContextUnitPayload

from contextunity.forge.lab.core.exceptions import (
    ContextForgeLabError,
    ForgeBrainDataContractError,
    ForgeBrainDataError,
    ForgeBrainQueryError,
    ForgeBrainSearchError,
    ForgeLabInvalidArgumentError,
)


def _applied(*cells: SearchCell) -> SearchCellsResult:
    return SearchCellsResult(
        cells=cells,
        summary=SearchCellsSummary(
            decision="applied",
            effective_scope=SearchScope(mode="tenant"),
        ),
    )


class _SearchBrain:
    def __init__(self) -> None:
        self.search_kwargs: dict[str, object] = {}

    async def search_cells(self, **kwargs: object) -> SearchCellsResult:
        self.search_kwargs = kwargs
        return _applied(
            SearchCell(
                id="doc-cell",
                tenant_id="_doc",
                cell_kind="documentation",
                content="Runtime caller and fail-closed gate are required.",
                score=0.8125,
                source_type="documentation",
                metadata={
                    "service": "contextunity.docs",
                    "doc_type": "documentation",
                    "section": "Architecture gates",
                    "source_path": "docs/architecture/code-quality.md",
                },
            )
        )

    async def get_cell(self, **_kwargs: object) -> ContextUnitPayload:
        return {"id": "doc-cell", "content_hash": "sha256:doc-cell"}

    async def get_cell_embedding_status(self, **_kwargs: object) -> ContextUnitPayload:
        return {"status": "ready"}


class _FailingSearchBrain:
    async def search_cells(self, **_kwargs: object) -> SearchCellsResult:
        raise RuntimeError("brain unavailable")


class _FailingQueryBrain:
    async def get_cell(self, **_kwargs: object) -> ContextUnitPayload | None:
        raise RuntimeError("brain unavailable")

    async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        raise RuntimeError("brain unavailable")

    async def query_all_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        raise RuntimeError("brain unavailable")


def _data_contract_error() -> Exception:
    from contextunity.core.exceptions import PlatformServiceError

    return PlatformServiceError(
        "Brain SearchCells failed",
        upstream_error_code="BRAIN_CELL_DATA_CONTRACT_ERROR",
    )


class _DataContractSearchBrain:
    async def search_cells(self, **_kwargs: object) -> SearchCellsResult:
        raise _data_contract_error()


class _DataContractQueryBrain:
    async def get_cell(self, **_kwargs: object) -> ContextUnitPayload | None:
        raise _data_contract_error()

    async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        raise _data_contract_error()

    async def query_all_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        raise _data_contract_error()


class _PagedBrain:
    source_path = "docs/architecture/forge-service.md"

    def __init__(self) -> None:
        from contextunity.forge.lab.mcp.tools.docs_sources import deterministic_chunk_id

        self.get_cell_calls: list[str] = []
        self.status_calls: list[str] = []
        records: list[ContextUnitPayload] = [
            {
                "id": deterministic_chunk_id(self.source_path, index),
                "content": f"chunk {index}",
                "content_hash": f"sha256:{index}",
                "source_type": "documentation",
                "cell_kind": "documentation",
                "metadata": {
                    "source_path": self.source_path,
                    "section": f"Section {index}",
                    "doc_type": "documentation",
                    "chunk_index": index,
                },
            }
            for index in range(4)
        ]
        # Storage order is deliberately unrelated to chunk order.
        self.records = {str(record["id"]): record for record in reversed(records)}

    async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        raise AssertionError("get_doc must not depend on QueryCells storage ordering")

    async def get_cell(self, **kwargs: object) -> ContextUnitPayload | None:
        cell_id = str(kwargs["cell_id"])
        self.get_cell_calls.append(cell_id)
        return self.records.get(cell_id)

    async def get_cell_embedding_status(self, **kwargs: object) -> ContextUnitPayload:
        self.status_calls.append(str(kwargs["cell_id"]))
        return {"status": "ready"}


class _ConcurrencyTrackingBrain(_PagedBrain):
    def __init__(self) -> None:
        super().__init__()
        self.active = 0
        self.max_active = 0

    async def get_cell(self, **kwargs: object) -> ContextUnitPayload | None:
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0)
            return await super().get_cell(**kwargs)
        finally:
            self.active -= 1


@pytest.mark.asyncio
async def test_search_docs_uses_semantic_brain_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _SearchBrain()

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    results = await docs.search_docs(
        "runtime caller fail closed",
        service="contextunity.docs",
        limit=3,
    )

    assert brain.search_kwargs == {
        "tenant_id": "_doc",
        "query_text": "runtime caller fail closed",
        "scope": SearchScope(mode="tenant"),
        "limit": 3,
        "cell_kinds": ("documentation",),
        "source_types": ("documentation",),
        "metadata_filter": SearchCellsMetadataFilter(service="contextunity.docs"),
    }
    assert results.model_dump() == {
        "result_count": 1,
        "result_limit": 3,
        "truncated": False,
        "items": [
            {
                "content": "Runtime caller and fail-closed gate are required.",
                "score": 0.8125,
                "service": "contextunity.docs",
                "doc_type": "documentation",
                "section": "Architecture gates",
                "source_path": "docs/architecture/code-quality.md",
                "index_status": "ready",
                "content_truncated": False,
            }
        ],
    }


@pytest.mark.asyncio
async def test_search_docs_returns_bounded_line_aware_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _SearchBrain()
    content = "\n".join(
        f"complete line {index}: " + ("documentation word " * 12) for index in range(12)
    )

    async def search(**kwargs: object) -> SearchCellsResult:
        brain.search_kwargs = kwargs
        return _applied(
            SearchCell(
                id="long-doc-cell",
                tenant_id="_doc",
                cell_kind="documentation",
                content=content,
                score=0.75,
                source_type="documentation",
                metadata={
                    "service": "contextunity.docs",
                    "doc_type": "documentation",
                    "section": "Long section",
                    "source_path": "docs/long.md",
                },
            )
        )

    brain.search_cells = search

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    result = (await docs.search_docs("documentation", limit=1)).items[0]

    assert result.content_truncated is True
    assert result.content.endswith("\n…")
    assert len(result.content) <= docs.MAX_DOC_SEARCH_PREVIEW_CHARS + 2
    assert result.content.splitlines()[:-1] == content.splitlines()[:2]


@pytest.mark.asyncio
async def test_search_docs_applies_aggregate_response_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _SearchBrain()
    base = (await brain.search_cells()).cells[0]

    async def search(**_kwargs: object) -> SearchCellsResult:
        return _applied(
            *(
                base.model_copy(
                    update={
                        "id": f"result-{index}",
                        "metadata": {
                            **base.metadata,
                            "source_path": f"docs/{'x' * 900}-{index}.md",
                        },
                    }
                )
                for index in range(4)
            )
        )

    brain.search_cells = search

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    monkeypatch.setattr(docs, "MAX_DOC_RESPONSE_BYTES", 2_500)

    result = await docs.search_docs("documentation", limit=4)

    assert 0 < result.result_count < 4
    assert result.truncated is True
    assert len(result.model_dump_json().encode()) <= docs.MAX_DOC_RESPONSE_BYTES


def test_search_preview_falls_back_to_complete_words_for_one_long_line() -> None:
    from contextunity.forge.lab.mcp.tools import docs

    preview, truncated = docs._search_content_preview("documentation " * 200)

    assert truncated is True
    assert preview.endswith("documentation\n…")
    assert len(preview) <= docs.MAX_DOC_SEARCH_PREVIEW_CHARS + 2


def test_search_preview_returns_at_most_five_complete_lines() -> None:
    from contextunity.forge.lab.mcp.tools import docs

    content = "\n".join(f"line {index}" for index in range(6))
    preview, truncated = docs._search_content_preview(content)

    assert truncated is True
    assert preview.splitlines() == ["line 0", "line 1", "line 2", "line 3", "line 4", "…"]


@pytest.mark.asyncio
async def test_search_docs_bounds_status_fanout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _SearchBrain()
    base_result = (await brain.search_cells()).cells[0]

    async def search(**kwargs: object) -> SearchCellsResult:
        brain.search_kwargs = kwargs
        return _applied(*(base_result for _ in range(24)))

    brain.search_cells = search
    active = 0
    maximum = 0

    async def status(_brain: object, _cell_id: str) -> str:
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        try:
            await asyncio.sleep(0)
            return "ready"
        finally:
            active -= 1

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    monkeypatch.setattr(docs, "_search_index_status", status)

    await docs.search_docs("runtime caller", limit=24)

    assert maximum <= docs.MAX_PARALLEL_SEARCH_STATUS_READS


@pytest.mark.asyncio
async def test_search_docs_status_fanout_has_aggregate_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _SearchBrain()

    async def blocked(_brain: object, _cell_id: str) -> str:
        await asyncio.Event().wait()
        return "ready"

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    monkeypatch.setattr(docs, "_search_index_status", blocked)
    monkeypatch.setattr(docs, "SEARCH_STATUS_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(ForgeBrainSearchError):
        await docs.search_docs("runtime caller")


@pytest.mark.asyncio
async def test_get_doc_is_deterministically_paged_and_status_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _PagedBrain()

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    result = await docs.get_doc(
        "docs/architecture/forge-service.md",
        limit=2,
        offset=0,
    )

    from contextunity.forge.lab.mcp.tools.docs_sources import deterministic_chunk_id

    assert brain.get_cell_calls == [
        deterministic_chunk_id(brain.source_path, index) for index in range(3)
    ]
    assert brain.status_calls == []
    assert result.chunk_count == 2
    assert result.truncated is True
    assert result.next_offset == 2
    assert [chunk.chunk_index for chunk in result.chunks] == [0, 1]
    assert {chunk.index_status for chunk in result.chunks} == {"not_reported"}

    second = await docs.get_doc(brain.source_path, limit=2, offset=result.next_offset or 0)
    assert [chunk.chunk_index for chunk in second.chunks] == [2, 3]
    assert second.next_offset is None
    assert brain.get_cell_calls[-3:] == [
        deterministic_chunk_id(brain.source_path, index) for index in range(2, 5)
    ]


@pytest.mark.asyncio
async def test_get_doc_applies_response_byte_budget_without_splitting_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _PagedBrain()
    for record in brain.records.values():
        record["content"] = "x" * 600

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    monkeypatch.setattr(docs, "MAX_DOC_RESPONSE_BYTES", 1_600)

    result = await docs.get_doc(brain.source_path, limit=4)

    assert 0 < result.chunk_count < 4
    assert all(chunk.content == "x" * 600 for chunk in result.chunks)
    assert result.truncated is True
    assert result.next_offset == result.chunk_count
    assert len(result.model_dump_json().encode()) <= docs.MAX_DOC_RESPONSE_BYTES


@pytest.mark.asyncio
async def test_get_doc_rejects_oversized_indexed_chunks_before_status_fanout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _PagedBrain()
    from contextunity.core.sdk.payload import get_int, get_json_dict

    first_record = next(
        record
        for record in brain.records.values()
        if get_int(get_json_dict(record, "metadata"), "chunk_index") == 0
    )
    first_record["content"] = "x" * (docs.MAX_DOC_CHUNK_CHARS + 1)

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    with pytest.raises(ForgeBrainDataError):
        await docs.get_doc("docs/architecture/forge-service.md", limit=2)

    assert brain.status_calls == []


@pytest.mark.asyncio
async def test_get_doc_rejects_mismatched_deterministic_chunk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.sdk.payload import get_json_dict

    from contextunity.forge.lab.mcp.tools import docs

    brain = _PagedBrain()
    first_record = next(iter(brain.records.values()))
    get_json_dict(first_record, "metadata")["source_path"] = "docs/other.md"

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    with pytest.raises(ForgeBrainDataError):
        await docs.get_doc(brain.source_path, limit=4)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "service", "doc_type"),
    [
        ("", None, None),
        ("q" * 4_097, None, None),
        ("valid", "s" * 257, None),
        ("valid", None, "d" * 129),
    ],
)
async def test_search_docs_rejects_unbounded_inputs_before_brain(
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    service: str | None,
    doc_type: str | None,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    @asynccontextmanager
    async def _brain_context():
        pytest.fail("invalid search input must reject before Brain opens")
        yield _SearchBrain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    with pytest.raises(ForgeLabInvalidArgumentError):
        await docs.search_docs(query, service=service, doc_type=doc_type)


@pytest.mark.asyncio
async def test_search_docs_propagates_brain_failure_without_logging_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    @asynccontextmanager
    async def _brain_context():
        yield _FailingSearchBrain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    with pytest.raises(ForgeBrainSearchError, match="Brain search failed"):
        await docs.search_docs("runtime caller")
    assert "search_docs Brain request failed" in caplog.text
    assert "brain unavailable" not in caplog.text


@pytest.mark.asyncio
async def test_get_doc_rejects_non_documentation_cell_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _PagedBrain()
    first = next(iter(brain.records.values()))
    first["cell_kind"] = "document"

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    with pytest.raises(ForgeBrainDataError):
        await docs.get_doc(brain.source_path, limit=4)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["list_docs", "doc_stats"])
async def test_doc_aggregates_request_exact_documentation_pair(
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    class _Brain:
        kwargs: dict[str, object] = {}

        async def query_all_cells(self, **kwargs: object) -> list[dict[str, object]]:
            self.kwargs = kwargs
            return []

    brain = _Brain()

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    await getattr(docs, tool)()
    assert brain.kwargs["cell_kind"] == "documentation"
    assert brain.kwargs["source_type"] == "documentation"


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["list_docs", "doc_stats"])
async def test_doc_aggregates_reject_unbounded_persisted_identity(
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    class _Brain:
        async def query_all_cells(self, **_kwargs: object) -> list[dict[str, object]]:
            return [
                {
                    "cell_kind": "documentation",
                    "source_type": "documentation",
                    "metadata": {
                        "source_path": "/host/private/docs.md",
                        "service": "contextunity.docs",
                        "doc_type": "guide",
                    },
                }
            ]

    @asynccontextmanager
    async def _brain_context():
        yield _Brain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    with pytest.raises(ForgeBrainDataError):
        await getattr(docs, tool)()


@pytest.mark.asyncio
async def test_list_docs_rejects_aggregate_over_byte_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    class _Brain:
        async def query_all_cells(self, **_kwargs: object) -> list[dict[str, object]]:
            return [
                {
                    "cell_kind": "documentation",
                    "source_type": "documentation",
                    "metadata": {
                        "source_path": "docs/example.md",
                        "service": "contextunity.docs",
                        "doc_type": "guide",
                    },
                }
            ]

    @asynccontextmanager
    async def _brain_context():
        yield _Brain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    monkeypatch.setattr(docs, "MAX_DOC_RESPONSE_BYTES", 8)
    with pytest.raises(ForgeBrainDataError):
        await docs.list_docs()


def test_forge_preserves_typed_brain_error_code() -> None:
    from contextunity.core.exceptions import PlatformServiceError

    from contextunity.forge.lab.mcp.tools import docs

    upstream = PlatformServiceError(
        "Brain SearchCells failed",
        upstream_error_code="BRAIN_CELL_DATA_CONTRACT_ERROR",
    )
    with pytest.raises(ContextForgeLabError) as captured:
        docs._raise_brain_failure(upstream, ForgeBrainSearchError)

    assert captured.value.code == "FORGE_BRAIN_DATA_CONTRACT"
    assert str(captured.value) == "Brain documentation data contract is invalid"


@pytest.mark.asyncio
async def test_mcp_maps_platform_error_without_exposing_upstream_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import docs
    from contextunity.forge.mcp import server

    @asynccontextmanager
    async def _brain_context():
        yield _FailingSearchBrain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    local_server = server.create_local_mcp()

    with pytest.raises(ToolError) as captured:
        await local_server.call_tool("search_docs", {"query": "runtime caller"})

    assert json.loads(str(captured.value)) == {
        "error_code": "FORGE_BRAIN_SEARCH_FAILED",
        "message": "Brain search failed",
        "remedy": "Retry after the configured Brain service is ready.",
        "retryable": True,
    }
    assert "brain unavailable" not in str(captured.value)


def test_forge_brain_errors_are_registered() -> None:
    from contextunity.core.exceptions import ErrorRegistry

    assert ErrorRegistry.get("FORGE_BRAIN_SEARCH_FAILED") is ForgeBrainSearchError
    assert ErrorRegistry.get("FORGE_BRAIN_QUERY_FAILED") is ForgeBrainQueryError
    assert ErrorRegistry.get("FORGE_BRAIN_DATA_INVALID") is ForgeBrainDataError
    assert ErrorRegistry.get("FORGE_BRAIN_DATA_CONTRACT") is ForgeBrainDataContractError


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "brain", "call"),
    [
        (
            "search_docs",
            "_DataContractSearchBrain",
            lambda docs: docs.search_docs("runtime caller"),
        ),
        (
            "get_doc",
            "_DataContractQueryBrain",
            lambda docs: docs.get_doc("docs/architecture/forge-service.md"),
        ),
        ("list_docs", "_DataContractQueryBrain", lambda docs: docs.list_docs()),
        ("doc_stats", "_DataContractQueryBrain", lambda docs: docs.doc_stats()),
    ],
)
async def test_doc_tools_preserve_data_contract_on_production_path(
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    brain: str,
    call: object,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brains = {
        "_DataContractSearchBrain": _DataContractSearchBrain(),
        "_DataContractQueryBrain": _DataContractQueryBrain(),
    }

    @asynccontextmanager
    async def _brain_context():
        yield brains[brain]

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    with pytest.raises(ForgeBrainDataContractError) as captured:
        await call(docs)  # type: ignore[operator]
    assert captured.value.code == "FORGE_BRAIN_DATA_CONTRACT"
    assert captured.value.retryable is False
    _ = tool


@pytest.mark.asyncio
async def test_mcp_maps_data_contract_without_exposing_upstream_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import docs
    from contextunity.forge.mcp import server

    @asynccontextmanager
    async def _brain_context():
        yield _DataContractSearchBrain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    local_server = server.create_local_mcp()

    with pytest.raises(ToolError) as captured:
        await local_server.call_tool("search_docs", {"query": "runtime caller"})

    assert json.loads(str(captured.value)) == {
        "error_code": "FORGE_BRAIN_DATA_CONTRACT",
        "message": "Brain documentation data contract is invalid",
        "remedy": "Run the Brain documentation visibility reconciliation before retrying.",
        "retryable": False,
    }
    assert "BRAIN_CELL_DATA_CONTRACT_ERROR" not in str(captured.value)


@pytest.mark.asyncio
async def test_doc_queries_propagate_brain_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    @asynccontextmanager
    async def _brain_context():
        yield _FailingQueryBrain()

    monkeypatch.setattr(docs, "_open_brain", _brain_context)

    for query in (
        lambda: docs.get_doc("docs/architecture/forge-service.md"),
        docs.list_docs,
        docs.doc_stats,
    ):
        with pytest.raises(ForgeBrainQueryError) as captured:
            await query()
        assert str(captured.value) == "Brain query failed"
        assert "brain unavailable" not in str(captured.value)


@pytest.mark.asyncio
async def test_get_doc_bounds_parallel_brain_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.forge.lab.mcp.tools import docs

    brain = _ConcurrencyTrackingBrain()

    @asynccontextmanager
    async def _brain_context():
        yield brain

    monkeypatch.setattr(docs, "_open_brain", _brain_context)
    await docs.get_doc(brain.source_path, limit=32)

    assert brain.max_active <= docs.MAX_PARALLEL_DOC_READS
    assert brain.max_active > 1
