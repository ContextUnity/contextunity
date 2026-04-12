"""Documentation query tools — semantic search via Brain vectors.

These tools require a running Brain service. They query the 'workshop'
tenant in Brain for indexed documentation chunks.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from fastmcp import FastMCP

from contextunity.workshop.config import config

logger = get_contextunit_logger(__name__)

# Lazy Brain client — initialized on first use
_brain_client = None


def _get_brain() -> Any:
    """Get or create BrainClient singleton."""
    global _brain_client
    if _brain_client is None:
        from contextunity.core import BrainClient

        _brain_client = BrainClient(
            tenant_id=None, host=config.context_brain_url, token=config.get_system_token()
        )
        logger.info("BrainClient connected: %s", config.context_brain_url)
    return _brain_client


def register(mcp: FastMCP) -> None:
    """Register documentation query tools on the MCP server."""

    @mcp.tool(tags={"docs", "query"})
    async def search_docs(
        query: str,
        service: str | None = None,
        doc_type: str | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Semantic search across all indexed ContextUnity documentation.

        Args:
            query: Natural language search query.
            service: Filter by service name (e.g. "contextunity.brain"). Optional.
            doc_type: Filter by doc type ("fulldoc", "guide", "skill", "rule"). Optional.
            limit: Maximum results (default: 5).

        Returns:
            List of search results with content, score, source_path, section, service.
        """
        brain = _get_brain()
        source_types = ["documentation"]

        try:
            results = await brain.search(
                tenant_id=config.brain_tenant,
                query_text=query,
                limit=limit * 3,  # Over-fetch, then filter
                source_types=source_types,
            )
        except Exception as e:
            logger.error("search_docs failed: %s", e)
            return [{"error": f"Brain search failed: {e}"}]

        # Filter by metadata if requested
        filtered = []
        for r in results:
            meta = r.metadata or {}
            if service and meta.get("service") != service:
                continue
            if doc_type and meta.get("doc_type") != doc_type:
                continue
            filtered.append(
                {
                    "content": r.content,
                    "score": round(r.score, 4),
                    "service": meta.get("service", ""),
                    "doc_type": meta.get("doc_type", ""),
                    "section": meta.get("section", ""),
                    "source_path": meta.get("source_path", ""),
                }
            )
            if len(filtered) >= limit:
                break

        return filtered

    @mcp.tool(tags={"docs", "query"})
    async def get_doc(source_path: str) -> dict[str, Any]:
        """Get all chunks for a document by its source path.

        Args:
            source_path: Relative path from monorepo root
                         (e.g. "services/brain/contextunity.brain-fulldoc.md")

        Returns:
            Dict with source_path, chunk_count, chunks (ordered by section).
        """
        brain = _get_brain()

        try:
            # Search by exact source_path match
            results = await brain.search(
                tenant_id=config.brain_tenant,
                query_text=source_path,
                limit=100,
                source_types=["documentation"],
            )
        except Exception as e:
            logger.error("get_doc failed: %s", e)
            return {"error": f"Brain search failed: {e}"}

        # Filter to only matching source_path
        chunks = []
        for r in results:
            meta = r.metadata or {}
            if meta.get("source_path") == source_path:
                chunks.append(
                    {
                        "section": meta.get("section", ""),
                        "content": r.content,
                        "doc_type": meta.get("doc_type", ""),
                    }
                )

        return {
            "source_path": source_path,
            "chunk_count": len(chunks),
            "chunks": chunks,
        }

    @mcp.tool(tags={"docs", "query"})
    async def list_docs(
        service: str | None = None,
        doc_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """List indexed documents grouped by source path.

        Args:
            service: Filter by service name (optional).
            doc_type: Filter by doc type (optional).

        Returns:
            List of documents with source_path, service, doc_type, chunk_count.
        """
        brain = _get_brain()

        try:
            # Broad search to collect unique source_paths
            results = await brain.search(
                tenant_id=config.brain_tenant,
                query_text="documentation",
                limit=500,
                source_types=["documentation"],
            )
        except Exception as e:
            logger.error("list_docs failed: %s", e)
            return [{"error": f"Brain search failed: {e}"}]

        # Group by source_path
        docs: dict[str, dict[str, Any]] = {}
        for r in results:
            meta = r.metadata or {}
            sp = meta.get("source_path", "unknown")

            if service and meta.get("service") != service:
                continue
            if doc_type and meta.get("doc_type") != doc_type:
                continue

            if sp not in docs:
                docs[sp] = {
                    "source_path": sp,
                    "service": meta.get("service", ""),
                    "doc_type": meta.get("doc_type", ""),
                    "chunk_count": 0,
                }
            docs[sp]["chunk_count"] += 1

        return sorted(docs.values(), key=lambda d: d["source_path"])

    @mcp.tool(tags={"docs", "query"})
    async def doc_stats() -> dict[str, Any]:
        """Documentation index statistics.

        Returns:
            Dict with total_docs, total_chunks, per_service counts,
            per_type counts, tenant.
        """
        brain = _get_brain()

        try:
            results = await brain.search(
                tenant_id=config.brain_tenant,
                query_text="documentation",
                limit=1000,
                source_types=["documentation"],
            )
        except Exception as e:
            logger.error("doc_stats failed: %s", e)
            return {"error": f"Brain search failed: {e}"}

        # Aggregate stats
        source_paths: set[str] = set()
        by_service: dict[str, int] = {}
        by_type: dict[str, int] = {}

        for r in results:
            meta = r.metadata or {}
            sp = meta.get("source_path", "")
            svc = meta.get("service", "unknown")
            dt = meta.get("doc_type", "unknown")

            source_paths.add(sp)
            by_service[svc] = by_service.get(svc, 0) + 1
            by_type[dt] = by_type.get(dt, 0) + 1

        return {
            "tenant": config.brain_tenant,
            "total_documents": len(source_paths),
            "total_chunks": len(results),
            "by_service": dict(sorted(by_service.items())),
            "by_type": dict(sorted(by_type.items())),
        }
