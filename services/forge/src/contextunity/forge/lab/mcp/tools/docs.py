"""Documentation query tools over canonical BrainCells.

These tools require a running Brain service. They query the ``_doc``
tenant in Brain for indexed documentation chunks.

Token wiring: Brain token from ``resolve_operator_bearer_string()`` (env
``CU_FORGE_MCP_BEARER`` / ``CU_FORGE_BOOTSTRAP_BEARER``). No local
``mint_service_token`` calls.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import PurePosixPath
from typing import Annotated, NoReturn, TypedDict

from contextunity.core import BrainClient, get_contextunit_logger
from contextunity.core.sdk.payload import get_int, get_json_dict, get_str
from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchScope
from contextunity.core.tenant_policy import DOC_TENANT_ID
from contextunity.core.types import ContextUnitPayload, JsonDict, is_object_mapping
from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from contextunity.forge.config import get_config
from contextunity.forge.documentation.sources import deterministic_chunk_id
from contextunity.forge.lab.brain_client import (
    brain_client_from_operator_bearer,
    require_system_operator,
)
from contextunity.forge.lab.core.exceptions import (
    ContextForgeLabError,
    ForgeBrainDataContractError,
    ForgeBrainDataError,
    ForgeBrainQueryError,
    ForgeBrainSearchError,
    ForgeLabInvalidArgumentError,
)

logger = get_contextunit_logger(__name__)
SOURCE_TYPE = "documentation"
MAX_DOC_CHUNKS = 64
DEFAULT_DOC_CHUNKS = 32
MAX_PARALLEL_DOC_READS = 8
MAX_PARALLEL_SEARCH_STATUS_READS = 8
SEARCH_STATUS_TIMEOUT_SECONDS = 10.0
MAX_DOC_OFFSET = 100_000
MAX_DOC_CHUNK_CHARS = 4_096
MAX_DOC_SEARCH_PREVIEW_CHARS = 500
MAX_DOC_SEARCH_PREVIEW_LINES = 5
MAX_DOC_RESPONSE_BYTES = 48 * 1_024
MAX_DOC_SECTION_CHARS = 512
MAX_DOC_TYPE_CHARS = 128
MAX_DOC_SERVICE_CHARS = 256
MAX_DOC_SOURCE_PATH_CHARS = 4_096
MAX_DOC_SEARCH_QUERY_CHARS = 4_096
MAX_DOC_INDEX_RECORDS = 10_000
MAX_DOC_INDEX_INPUT_BYTES = 64 * 1_024 * 1_024


class DocSearchItem(BaseModel):
    """One bounded semantic documentation search result."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(max_length=MAX_DOC_SEARCH_PREVIEW_CHARS + 2)
    content_truncated: bool
    score: float
    service: str = Field(max_length=MAX_DOC_SERVICE_CHARS)
    doc_type: str = Field(max_length=MAX_DOC_TYPE_CHARS)
    section: str = Field(max_length=MAX_DOC_SECTION_CHARS)
    source_path: str = Field(max_length=MAX_DOC_SOURCE_PATH_CHARS)
    index_status: str


class DocSearchResponse(BaseModel):
    """Byte-bounded semantic search page."""

    model_config = ConfigDict(extra="forbid")

    result_count: int = Field(ge=0)
    result_limit: int = Field(ge=1, le=100)
    truncated: bool
    items: list[DocSearchItem] = Field(default_factory=list)


class DocListItem(TypedDict):
    source_path: str
    service: str
    doc_type: str
    chunk_count: int


class DocStatsResult(TypedDict):
    tenant: str
    total_documents: int
    total_chunks: int
    by_service: dict[str, int]
    by_type: dict[str, int]


class DocumentChunk(BaseModel):
    """One documentation chunk returned by the MCP read contract."""

    model_config = ConfigDict(extra="forbid")

    section: str = Field(max_length=MAX_DOC_SECTION_CHARS)
    content: str = Field(max_length=MAX_DOC_CHUNK_CHARS)
    doc_type: str = Field(max_length=MAX_DOC_TYPE_CHARS)
    index_status: str
    chunk_index: int = Field(ge=0)


class DocumentResponse(BaseModel):
    """Stable, non-recursive response for one documentation source."""

    model_config = ConfigDict(extra="forbid")

    source_path: str = Field(max_length=MAX_DOC_SOURCE_PATH_CHARS)
    chunk_count: int = Field(ge=0)
    chunk_limit: int = Field(ge=1, le=MAX_DOC_CHUNKS)
    next_offset: int | None = Field(default=None, ge=0)
    truncated: bool
    chunks: list[DocumentChunk] = Field(default_factory=list)


def _raise_brain_failure(exc: Exception, fallback: type[ContextForgeLabError]) -> NoReturn:
    details: object = getattr(exc, "details", None)
    upstream_code: object = (
        details.get("upstream_error_code") if is_object_mapping(details) else None
    )
    if upstream_code == "BRAIN_CELL_DATA_CONTRACT_ERROR":
        raise ForgeBrainDataContractError(upstream_service="Brain") from exc
    if is_object_mapping(details):
        raise fallback(str(exc)) from exc
    raise fallback() from exc


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    """Open a Brain client bound to the bearer of this MCP tool call."""
    client = brain_client_from_operator_bearer(label="docs")
    require_system_operator(client)
    try:
        yield client
    finally:
        await client.close()


def _bounded_index_text(
    value: ContextUnitPayload | JsonDict,
    field: str,
    *,
    max_chars: int,
) -> str:
    text = get_str(value, field)
    if len(text) > max_chars:
        raise ForgeBrainDataError()
    return text


def _project_doc_metadata(record: ContextUnitPayload) -> tuple[str, str, str]:
    """Validate persisted document identity before MCP aggregation."""
    metadata = _metadata(record)
    if (
        get_str(record, "cell_kind") != "documentation"
        or get_str(record, "source_type") != SOURCE_TYPE
    ):
        raise ForgeBrainDataError()
    source_path = _bounded_index_text(
        metadata,
        "source_path",
        max_chars=MAX_DOC_SOURCE_PATH_CHARS,
    )
    service = _bounded_index_text(metadata, "service", max_chars=MAX_DOC_SERVICE_CHARS)
    doc_type = _bounded_index_text(metadata, "doc_type", max_chars=MAX_DOC_TYPE_CHARS)
    path = PurePosixPath(source_path)
    if not source_path or path.is_absolute() or ".." in path.parts or "\\" in source_path:
        raise ForgeBrainDataError()
    return source_path, service, doc_type


def _bounded_json_size(value: object) -> None:
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_DOC_RESPONSE_BYTES:
        raise ForgeBrainDataError()


def _search_content_preview(text: str) -> tuple[str, bool]:
    """Return a compact preview without cutting an ordinary line or word."""
    lines = text.splitlines()
    if len(text) <= MAX_DOC_SEARCH_PREVIEW_CHARS and len(lines) <= MAX_DOC_SEARCH_PREVIEW_LINES:
        return text, False

    selected: list[str] = []
    for line in lines:
        candidate = "\n".join((*selected, line))
        if (
            len(selected) >= MAX_DOC_SEARCH_PREVIEW_LINES
            or len(candidate) > MAX_DOC_SEARCH_PREVIEW_CHARS
        ):
            break
        selected.append(line)

    if not selected:
        prefix = text[:MAX_DOC_SEARCH_PREVIEW_CHARS]
        split_at = max(prefix.rfind(" "), prefix.rfind("\t"))
        if split_at > 0:
            prefix = prefix[:split_at]
        selected.append(prefix.rstrip())

    return "\n".join(selected) + "\n…", True


def _document_response_size(response: DocumentResponse) -> int:
    encoded = json.dumps(
        response.model_dump(mode="json"),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    return len(encoded)


def _tenant() -> str:
    """Return the exact production documentation tenant or fail closed."""
    configured = get_config().brain_tenant
    if configured != DOC_TENANT_ID:
        raise ForgeLabInvalidArgumentError("Documentation tenant must be _doc")
    return DOC_TENANT_ID


def _metadata(record: ContextUnitPayload) -> JsonDict:
    """Narrow one BrainCell metadata field at the MCP boundary."""
    return get_json_dict(record, "metadata")


def _document_chunk(record: ContextUnitPayload) -> DocumentChunk:
    return DocumentChunk(
        section=_bounded_index_text(_metadata(record), "section", max_chars=MAX_DOC_SECTION_CHARS),
        content=_bounded_index_text(record, "content", max_chars=MAX_DOC_CHUNK_CHARS),
        doc_type=_bounded_index_text(_metadata(record), "doc_type", max_chars=MAX_DOC_TYPE_CHARS),
        index_status="not_reported",
        chunk_index=get_int(_metadata(record), "chunk_index"),
    )


def _bounded_document_response(
    *,
    source_path: str,
    offset: int,
    limit: int,
    matching: list[ContextUnitPayload],
) -> DocumentResponse:
    chunks: list[DocumentChunk] = []
    for record in matching[:limit]:
        candidate_chunks = [*chunks, _document_chunk(record)]
        candidate_truncated = len(matching) > len(candidate_chunks)
        candidate_response = DocumentResponse(
            source_path=source_path,
            chunk_count=len(candidate_chunks),
            chunk_limit=limit,
            next_offset=offset + len(candidate_chunks) if candidate_truncated else None,
            truncated=candidate_truncated,
            chunks=candidate_chunks,
        )
        if _document_response_size(candidate_response) > MAX_DOC_RESPONSE_BYTES:
            if not chunks:
                raise ForgeBrainDataError()
            break
        chunks = candidate_chunks

    truncated = len(matching) > len(chunks)
    response = DocumentResponse(
        source_path=source_path,
        chunk_count=len(chunks),
        chunk_limit=limit,
        next_offset=offset + len(chunks) if truncated else None,
        truncated=truncated,
        chunks=chunks,
    )
    if _document_response_size(response) > MAX_DOC_RESPONSE_BYTES:
        raise ForgeBrainDataError()
    return response


async def _index_status(brain: BrainClient, record: ContextUnitPayload) -> str:
    """Resolve current embedding status instead of trusting stored metadata."""
    cell_id = get_str(record, "id")
    content_hash = get_str(record, "content_hash")
    if not cell_id or not content_hash:
        return "missing"
    status = await brain.get_cell_embedding_status(
        tenant_id=_tenant(),
        cell_id=cell_id,
        content_hash=content_hash,
    )
    return get_str(status, "status") or "missing"


async def _search_index_status(brain: BrainClient, cell_id: str) -> str:
    """Resolve embedding status for one typed semantic-search result."""
    record = await brain.get_cell(tenant_id=_tenant(), cell_id=cell_id)
    if record is None:
        return "missing"
    return await _index_status(brain, record)


def _matches_filters(meta: JsonDict, *, service: str | None, doc_type: str | None) -> bool:
    return (service is None or get_str(meta, "service") == service) and (
        doc_type is None or get_str(meta, "doc_type") == doc_type
    )


async def search_docs(
    query: Annotated[
        str,
        Field(
            min_length=1,
            max_length=MAX_DOC_SEARCH_QUERY_CHARS,
            description="Semantic documentation query, maximum 4096 characters.",
        ),
    ],
    service: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=MAX_DOC_SERVICE_CHARS,
            description=(
                "Optional exact component filter, for example brain, forge, router, or worker."
            ),
        ),
    ] = None,
    doc_type: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=MAX_DOC_TYPE_CHARS,
            description="Optional exact documentation-type metadata filter.",
        ),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum results; default 5.")] = 5,
) -> DocSearchResponse:
    """Return a byte-bounded semantic search page; use get_doc for full chunks."""
    if (
        not query
        or len(query) > MAX_DOC_SEARCH_QUERY_CHARS
        or (service is not None and (not service or len(service) > MAX_DOC_SERVICE_CHARS))
        or (doc_type is not None and (not doc_type or len(doc_type) > MAX_DOC_TYPE_CHARS))
        or limit < 1
        or limit > 100
    ):
        raise ForgeLabInvalidArgumentError("Invalid documentation search bounds")
    tenant = _tenant()
    async with _open_brain() as brain:
        try:
            metadata_filter = SearchCellsMetadataFilter(service=service, doc_type=doc_type)
            search_result = await brain.search_cells(
                tenant_id=tenant,
                query_text=query,
                scope=SearchScope(mode="tenant"),
                cell_kinds=("documentation",),
                source_types=(SOURCE_TYPE,),
                metadata_filter=metadata_filter,
                limit=limit,
            )
            results = search_result.require_applied()
            filtered_results = [
                result
                for result in results
                if _matches_filters(result.metadata, service=service, doc_type=doc_type)
            ][:limit]
            for result in filtered_results:
                if (
                    result.cell_kind != "documentation"
                    or result.source_type != SOURCE_TYPE
                    or len(result.content) > MAX_DOC_CHUNK_CHARS
                ):
                    raise ForgeBrainDataError()
                _bounded_index_text(result.metadata, "service", max_chars=MAX_DOC_SERVICE_CHARS)
                _bounded_index_text(result.metadata, "doc_type", max_chars=MAX_DOC_TYPE_CHARS)
                _bounded_index_text(result.metadata, "section", max_chars=MAX_DOC_SECTION_CHARS)
                _bounded_index_text(
                    result.metadata,
                    "source_path",
                    max_chars=MAX_DOC_SOURCE_PATH_CHARS,
                )
            status_slots = asyncio.Semaphore(MAX_PARALLEL_SEARCH_STATUS_READS)

            async def bounded_status(cell_id: str) -> str:
                async with status_slots:
                    return await _search_index_status(brain, cell_id)

            status_values = await asyncio.wait_for(
                asyncio.gather(*(bounded_status(result.id) for result in filtered_results)),
                timeout=SEARCH_STATUS_TIMEOUT_SECONDS,
            )
            statuses = {
                result.id: status
                for result, status in zip(filtered_results, status_values, strict=True)
            }
        except ForgeBrainDataError:
            raise
        except Exception as exc:
            logger.warning("search_docs Brain request failed")
            _raise_brain_failure(exc, ForgeBrainSearchError)

    items: list[DocSearchItem] = []
    for result in filtered_results:
        content, content_truncated = _search_content_preview(result.content)
        item = DocSearchItem(
            content=content,
            content_truncated=content_truncated,
            score=round(result.score, 4),
            service=get_str(result.metadata, "service"),
            doc_type=get_str(result.metadata, "doc_type"),
            section=get_str(result.metadata, "section"),
            source_path=get_str(result.metadata, "source_path"),
            index_status=statuses.get(result.id, "missing"),
        )
        candidate = DocSearchResponse(
            result_count=len(items) + 1,
            result_limit=limit,
            truncated=len(items) + 1 < len(filtered_results),
            items=[*items, item],
        )
        if len(candidate.model_dump_json().encode()) > MAX_DOC_RESPONSE_BYTES:
            if not items:
                raise ForgeBrainDataError()
            break
        items.append(item)
    response = DocSearchResponse(
        result_count=len(items),
        result_limit=limit,
        truncated=len(items) < len(filtered_results),
        items=items,
    )
    if len(response.model_dump_json().encode()) > MAX_DOC_RESPONSE_BYTES:
        raise ForgeBrainDataError()
    return response


async def get_doc(
    source_path: Annotated[
        str,
        Field(
            max_length=4_096,
            description="Exact repository-relative source_path returned by search_docs.",
        ),
    ],
    limit: Annotated[
        int,
        Field(
            ge=1,
            le=MAX_DOC_CHUNKS,
            description=(
                "Maximum chunks requested; default 32, maximum 64. "
                "The response byte budget may return fewer with next_offset."
            ),
        ),
    ] = DEFAULT_DOC_CHUNKS,
    offset: Annotated[
        int,
        Field(
            ge=0,
            le=MAX_DOC_OFFSET,
            description="Deterministic chunk offset for pagination; default 0.",
        ),
    ] = 0,
) -> DocumentResponse:
    """Get intact chunks within a byte-bounded page; follow next_offset when truncated."""
    if (
        not source_path
        or len(source_path) > MAX_DOC_SOURCE_PATH_CHARS
        or limit < 1
        or limit > MAX_DOC_CHUNKS
        or offset < 0
        or offset > MAX_DOC_OFFSET
    ):
        raise ForgeLabInvalidArgumentError("Invalid documentation page bounds")
    tenant = _tenant()
    async with _open_brain() as brain:
        try:
            indexes = list(range(offset, offset + limit + 1))
            probe: list[ContextUnitPayload | None] = []
            for batch_start in range(0, len(indexes), MAX_PARALLEL_DOC_READS):
                batch = indexes[batch_start : batch_start + MAX_PARALLEL_DOC_READS]
                probe.extend(
                    await asyncio.gather(
                        *(
                            brain.get_cell(
                                tenant_id=tenant,
                                cell_id=deterministic_chunk_id(source_path, chunk_index),
                            )
                            for chunk_index in batch
                        )
                    )
                )
            matching: list[ContextUnitPayload] = []
            for position, (chunk_index, record) in enumerate(zip(indexes, probe, strict=True)):
                if record is None:
                    if any(candidate is not None for candidate in probe[position + 1 :]):
                        raise ForgeBrainDataError()
                    break
                metadata = _metadata(record)
                if (
                    get_str(metadata, "source_path") != source_path
                    or metadata.get("chunk_index") != chunk_index
                    or get_str(record, "cell_kind") != "documentation"
                    or get_str(record, "source_type") != SOURCE_TYPE
                ):
                    raise ForgeBrainDataError()
                matching.append(record)
            page = matching[:limit]
            for record in page:
                _bounded_index_text(_metadata(record), "section", max_chars=MAX_DOC_SECTION_CHARS)
                _bounded_index_text(record, "content", max_chars=MAX_DOC_CHUNK_CHARS)
                _bounded_index_text(_metadata(record), "doc_type", max_chars=MAX_DOC_TYPE_CHARS)
        except ForgeBrainDataError:
            raise
        except Exception as exc:
            logger.warning("get_doc Brain request failed")
            _raise_brain_failure(exc, ForgeBrainQueryError)

    return _bounded_document_response(
        source_path=source_path,
        offset=offset,
        limit=limit,
        matching=matching,
    )


async def list_docs(
    service: str | None = None,
    doc_type: str | None = None,
) -> list[DocListItem]:
    """List indexed documents grouped by source path."""
    tenant = _tenant()
    async with _open_brain() as brain:
        try:
            results = await brain.query_all_cells(
                tenant_id=tenant,
                query_text=None,
                source_type=SOURCE_TYPE,
                cell_kind="documentation",
                max_items=MAX_DOC_INDEX_RECORDS + 1,
                max_response_bytes=MAX_DOC_INDEX_INPUT_BYTES,
            )
        except ValueError as exc:
            raise ForgeBrainDataError() from exc
        except Exception as exc:
            logger.warning("list_docs Brain request failed")
            _raise_brain_failure(exc, ForgeBrainQueryError)

    if len(results) > MAX_DOC_INDEX_RECORDS:
        raise ForgeBrainDataError()
    docs: dict[str, DocListItem] = {}
    for record in results:
        meta = _metadata(record)
        source_path, persisted_service, persisted_doc_type = _project_doc_metadata(record)
        if not _matches_filters(meta, service=service, doc_type=doc_type):
            continue
        if source_path not in docs:
            docs[source_path] = {
                "source_path": source_path,
                "service": persisted_service,
                "doc_type": persisted_doc_type,
                "chunk_count": 0,
            }
        count = docs[source_path].get("chunk_count", 0)
        docs[source_path]["chunk_count"] = count + 1

    response = sorted(docs.values(), key=lambda document: document.get("source_path", ""))
    _bounded_json_size(response)
    return response


async def doc_stats() -> DocStatsResult:
    """Documentation index statistics."""
    tenant = _tenant()
    async with _open_brain() as brain:
        try:
            results = await brain.query_all_cells(
                tenant_id=tenant,
                query_text=None,
                source_type=SOURCE_TYPE,
                cell_kind="documentation",
                max_items=MAX_DOC_INDEX_RECORDS + 1,
                max_response_bytes=MAX_DOC_INDEX_INPUT_BYTES,
            )
        except ValueError as exc:
            raise ForgeBrainDataError() from exc
        except Exception as exc:
            logger.warning("doc_stats Brain request failed")
            _raise_brain_failure(exc, ForgeBrainQueryError)

    if len(results) > MAX_DOC_INDEX_RECORDS:
        raise ForgeBrainDataError()
    source_paths: set[str] = set()
    by_service: dict[str, int] = {}
    by_type: dict[str, int] = {}

    for record in results:
        source_path, service, doc_type = _project_doc_metadata(record)
        source_paths.add(source_path)
        service = service or "unknown"
        doc_type = doc_type or "unknown"
        by_service[service] = by_service.get(service, 0) + 1
        by_type[doc_type] = by_type.get(doc_type, 0) + 1

    response = DocStatsResult(
        tenant=tenant,
        total_documents=len(source_paths),
        total_chunks=len(results),
        by_service=dict(sorted(by_service.items())),
        by_type=dict(sorted(by_type.items())),
    )
    _bounded_json_size(response)
    return response


def register(mcp: FastMCP) -> None:
    """Register documentation query tools on the MCP server."""
    read_only = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    mcp.tool(
        name="search_docs",
        title="Search ContextUnity Documentation",
        description=(
            "Return a byte-bounded semantic search page with explicit truncation. Use this first "
            "to discover an exact source_path; require non-zero scores with index_status='ready', "
            "then call get_doc for full chunks."
        ),
        tags={"docs", "query"},
        annotations={**read_only, "title": "Search ContextUnity Documentation"},
    )(search_docs)
    mcp.tool(
        name="get_doc",
        title="Get Indexed ContextUnity Document",
        description=(
            "Return one bounded, deterministic page of indexed chunks for an exact "
            "source_path obtained from search_docs. Follow next_offset while truncated is "
            "true; chunk embedding status is honestly not_reported rather than triggering "
            "per-chunk RPCs. Reads only Brain's _doc index and never opens checkout files."
        ),
        tags={"docs", "query"},
        annotations={**read_only, "title": "Get Indexed ContextUnity Document"},
    )(get_doc)
