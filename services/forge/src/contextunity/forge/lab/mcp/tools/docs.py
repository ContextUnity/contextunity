"""Documentation query tools over canonical BrainCells.

These tools require a running Brain service. They query the ``_doc``
tenant in Brain for indexed documentation chunks.

Token wiring: Brain token from ``resolve_operator_bearer_string()`` (env
``CU_FORGE_MCP_BEARER`` / ``CU_FORGE_BOOTSTRAP_BEARER``). No local
``mint_service_token`` calls.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core import BrainClient, get_contextunit_logger
from contextunity.core.sdk.payload import get_float, get_json_dict, get_str
from contextunity.core.tenant_policy import resolve_documentation_tenant
from contextunity.core.types import ContextUnitPayload, JsonDict
from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from contextunity.forge.config import get_config
from contextunity.forge.lab.brain_client import brain_client_from_operator_bearer

logger = get_contextunit_logger(__name__)
SOURCE_TYPE = "documentation"


class DocumentChunk(BaseModel):
    """One documentation chunk returned by the MCP read contract."""

    model_config = ConfigDict(extra="forbid")

    section: str
    content: str
    doc_type: str
    index_status: str


class DocumentResponse(BaseModel):
    """Stable, non-recursive response for one documentation source."""

    model_config = ConfigDict(extra="forbid")

    source_path: str
    chunk_count: int = Field(ge=0)
    chunks: list[DocumentChunk] = Field(default_factory=list)
    error: str | None = None


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    """Open a Brain client bound to the bearer of this MCP tool call."""
    client = brain_client_from_operator_bearer(label="docs")
    try:
        yield client
    finally:
        await client.close()


def _tenant() -> str:
    """Return the configured doc tenant (ForgeConfig.brain_tenant, defaults to ``_doc``)."""
    configured = get_config().brain_tenant
    resolved = resolve_documentation_tenant(configured)
    if resolved != configured:
        logger.warning(
            "Unsupported documentation tenant %r; using safe fallback %r",
            configured,
            resolved,
        )
    return resolved


def _metadata(record: ContextUnitPayload) -> JsonDict:
    """Narrow one BrainCell metadata field at the MCP boundary."""
    return get_json_dict(record, "metadata")


async def _index_status(brain: BrainClient, record: ContextUnitPayload) -> str:
    """Resolve current embedding status instead of trusting stored metadata."""
    cell_id = get_str(record, "id")
    content_hash = get_str(record, "content_hash")
    if not cell_id or not content_hash:
        return "missing"
    status = await brain.get_cell_embedding_status(
        tenant_id=_tenant(), cell_id=cell_id, content_hash=content_hash
    )
    return get_str(status, "status") or "missing"


def _matches_filters(meta: JsonDict, *, service: str | None, doc_type: str | None) -> bool:
    return (service is None or get_str(meta, "service") == service) and (
        doc_type is None or get_str(meta, "doc_type") == doc_type
    )


async def search_docs(
    query: str,
    service: str | None = None,
    doc_type: str | None = None,
    limit: int = 5,
) -> list[JsonDict]:
    """Search indexed documentation BrainCells through the canonical cell API."""
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")
    async with _open_brain() as brain:
        try:
            results = await brain.query_cells(
                tenant_id=_tenant(),
                query_text=query,
                source_type=SOURCE_TYPE,
                limit=min(100, limit * 3),
            )
            statuses = {
                get_str(record, "id"): await _index_status(brain, record) for record in results
            }
        except Exception as e:
            logger.error("search_docs failed: %s", e)
            return [{"error": f"Brain search failed: {e}"}]

    filtered: list[JsonDict] = []
    for record in results:
        meta = _metadata(record)
        if not _matches_filters(meta, service=service, doc_type=doc_type):
            continue
        filtered.append(
            {
                "content": get_str(record, "content"),
                "score": round(get_float(record, "score"), 4),
                "service": get_str(meta, "service"),
                "doc_type": get_str(meta, "doc_type"),
                "section": get_str(meta, "section"),
                "source_path": get_str(meta, "source_path"),
                "index_status": statuses.get(get_str(record, "id"), "missing"),
            }
        )
        if len(filtered) >= limit:
            break

    return filtered


async def get_doc(source_path: str) -> DocumentResponse:
    """Get all chunks for a doc by its source path."""
    async with _open_brain() as brain:
        try:
            results = await brain.query_all_cells(
                tenant_id=_tenant(),
                query_text=None,
                source_type=SOURCE_TYPE,
                metadata_filter={"source_path": source_path},
                max_items=10_000,
            )
            statuses = {
                get_str(record, "id"): await _index_status(brain, record) for record in results
            }
        except Exception as e:
            logger.error("get_doc failed: %s", e)
            return DocumentResponse(
                source_path=source_path,
                chunk_count=0,
                error=f"Brain search failed: {e}",
            )

    chunks: list[DocumentChunk] = []
    for record in results:
        meta = _metadata(record)
        if get_str(meta, "source_path") == source_path:
            chunks.append(
                DocumentChunk(
                    section=get_str(meta, "section"),
                    content=get_str(record, "content"),
                    doc_type=get_str(meta, "doc_type"),
                    index_status=statuses.get(get_str(record, "id"), "missing"),
                )
            )

    return DocumentResponse(
        source_path=source_path,
        chunk_count=len(chunks),
        chunks=chunks,
    )


async def list_docs(
    service: str | None = None,
    doc_type: str | None = None,
) -> list[JsonDict]:
    """List indexed documents grouped by source path."""
    async with _open_brain() as brain:
        try:
            results = await brain.query_all_cells(
                tenant_id=_tenant(),
                query_text=None,
                source_type=SOURCE_TYPE,
                max_items=10_000,
            )
        except Exception as e:
            logger.error("list_docs failed: %s", e)
            return [{"error": f"Brain search failed: {e}"}]

    docs: dict[str, JsonDict] = {}
    for record in results:
        meta = _metadata(record)
        sp = get_str(meta, "source_path") or "unknown"
        if not _matches_filters(meta, service=service, doc_type=doc_type):
            continue
        if sp not in docs:
            docs[sp] = {
                "source_path": sp,
                "service": get_str(meta, "service"),
                "doc_type": get_str(meta, "doc_type"),
                "chunk_count": 0,
            }
        count = docs[sp].get("chunk_count", 0)
        docs[sp]["chunk_count"] = int(count) + 1 if isinstance(count, int) else 1

    return sorted(docs.values(), key=lambda document: get_str(document, "source_path"))


async def doc_stats() -> JsonDict:
    """Documentation index statistics."""
    async with _open_brain() as brain:
        try:
            results = await brain.query_all_cells(
                tenant_id=_tenant(),
                query_text=None,
                source_type=SOURCE_TYPE,
                max_items=10_000,
            )
        except Exception as e:
            logger.error("doc_stats failed: %s", e)
            return {"error": f"Brain search failed: {e}"}

    source_paths: set[str] = set()
    by_service: dict[str, int] = {}
    by_type: dict[str, int] = {}

    for record in results:
        meta = _metadata(record)
        sp = get_str(meta, "source_path")
        svc = get_str(meta, "service") or "unknown"
        dt = get_str(meta, "doc_type") or "unknown"
        if sp:
            source_paths.add(sp)
        by_service[svc] = by_service.get(svc, 0) + 1
        by_type[dt] = by_type.get(dt, 0) + 1

    return {
        "tenant": _tenant(),
        "total_documents": len(source_paths),
        "total_chunks": len(results),
        "by_service": dict(sorted(by_service.items())),
        "by_type": dict(sorted(by_type.items())),
    }


def register(mcp: FastMCP) -> None:
    """Register documentation query tools on the MCP server."""
    mcp.tool(name="search_docs", tags={"docs", "query"})(search_docs)
    mcp.tool(name="get_doc", tags={"docs", "query"})(get_doc)
    mcp.tool(name="list_docs", tags={"docs", "query"})(list_docs)
    mcp.tool(name="doc_stats", tags={"docs", "query"})(doc_stats)
