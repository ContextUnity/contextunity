"""Documentation query tools — semantic search via Brain vectors.

These tools require a running Brain service. They query the ``_doc``
tenant in Brain for indexed documentation chunks.

Token wiring: Brain token obtained via ``get_forge_session().get_brain_token()``
(Shield-issued session token). No local ``mint_service_token`` calls.
"""

from __future__ import annotations

from contextunity.core import BrainClient, get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.types import JsonDict, JsonValue
from fastmcp import FastMCP

from contextunity.forge.auth.session import get_forge_session
from contextunity.forge.config import get_config

logger = get_contextunit_logger(__name__)

_brain_client: BrainClient | None = None


def _get_brain() -> BrainClient:
    """Get or create BrainClient singleton using ForgeSession brain token."""
    global _brain_client
    if _brain_client is None:
        config = get_config()
        session = get_forge_session()
        token = session.get_brain_token()
        _brain_client = BrainClient(
            tenant_id=None,
            host=config.brain_url,
            token=token,
        )
        logger.info("BrainClient connected: %s", config.brain_url)
    return _brain_client


def _tenant() -> str:
    """Return the configured doc tenant (ForgeConfig.brain_tenant, defaults to ``_doc``)."""
    return get_config().brain_tenant


async def search_docs(
    query: str,
    service: str | None = None,
    doc_type: str | None = None,
    limit: int = 5,
) -> list[JsonDict]:
    """Semantic search across all indexed ContextUnity documentation."""
    brain = _get_brain()
    source_types = ["documentation"]
    try:
        results = await brain.search(
            tenant_id=_tenant(),
            query_text=query,
            limit=limit * 3,
            source_types=source_types,
        )
    except Exception as e:
        logger.error("search_docs failed: %s", e)
        return [{"error": f"Brain search failed: {e}"}]

    filtered: list[JsonDict] = []
    for r in results:
        meta = r.metadata
        if service and as_str(meta.get("service")) != service:
            continue
        if doc_type and as_str(meta.get("doc_type")) != doc_type:
            continue
        filtered.append(
            {
                "content": r.content,
                "score": round(r.score, 4),
                "service": as_str(meta.get("service")),
                "doc_type": as_str(meta.get("doc_type")),
                "section": as_str(meta.get("section")),
                "source_path": as_str(meta.get("source_path")),
            }
        )
        if len(filtered) >= limit:
            break

    return filtered


async def get_doc(source_path: str) -> JsonDict:
    """Get all chunks for a doc by its source path."""
    brain = _get_brain()
    try:
        results = await brain.search(
            tenant_id=_tenant(),
            query_text=source_path,
            limit=100,
            source_types=["documentation"],
        )
    except Exception as e:
        logger.error("get_doc failed: %s", e)
        return {"error": f"Brain search failed: {e}"}

    chunks: list[JsonDict] = []
    for r in results:
        meta = r.metadata
        if as_str(meta.get("source_path")) == source_path:
            chunks.append(
                {
                    "section": as_str(meta.get("section")),
                    "content": r.content,
                    "doc_type": as_str(meta.get("doc_type")),
                }
            )

    chunks_value: JsonValue = list(chunks)
    return {
        "source_path": source_path,
        "chunk_count": len(chunks),
        "chunks": chunks_value,
    }


async def list_docs(
    service: str | None = None,
    doc_type: str | None = None,
) -> list[JsonDict]:
    """List indexed documents grouped by source path."""
    brain = _get_brain()
    try:
        results = await brain.search(
            tenant_id=_tenant(),
            query_text="documentation",
            limit=500,
            source_types=["documentation"],
        )
    except Exception as e:
        logger.error("list_docs failed: %s", e)
        return [{"error": f"Brain search failed: {e}"}]

    docs: dict[str, JsonDict] = {}
    for r in results:
        meta = r.metadata
        sp = as_str(meta.get("source_path")) or "unknown"
        if service and as_str(meta.get("service")) != service:
            continue
        if doc_type and as_str(meta.get("doc_type")) != doc_type:
            continue
        if sp not in docs:
            docs[sp] = {
                "source_path": sp,
                "service": as_str(meta.get("service")),
                "doc_type": as_str(meta.get("doc_type")),
                "chunk_count": 0,
            }
        count = docs[sp].get("chunk_count", 0)
        docs[sp]["chunk_count"] = int(count) + 1 if isinstance(count, int) else 1

    return sorted(docs.values(), key=lambda d: as_str(d.get("source_path")))


async def doc_stats() -> JsonDict:
    """Documentation index statistics."""
    brain = _get_brain()
    try:
        results = await brain.search(
            tenant_id=_tenant(),
            query_text="documentation",
            limit=1000,
            source_types=["documentation"],
        )
    except Exception as e:
        logger.error("doc_stats failed: %s", e)
        return {"error": f"Brain search failed: {e}"}

    source_paths: set[str] = set()
    by_service: dict[str, int] = {}
    by_type: dict[str, int] = {}

    for r in results:
        meta = r.metadata
        sp = as_str(meta.get("source_path"))
        svc = as_str(meta.get("service")) or "unknown"
        dt = as_str(meta.get("doc_type")) or "unknown"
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
