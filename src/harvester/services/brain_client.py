"""
BrainTaxonomyClient for ContextCommerce.

Provides access to ContextBrain services:
- Taxonomy search (keyword + vector)
- Gardener queue (write pending items)
"""

import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass

from django.conf import settings

logger = logging.getLogger(__name__)

# Try to import async DB driver
try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None


@dataclass
class TaxonomyMatch:
    """Result of a taxonomy search."""

    path: str  # ltree path e.g. "categories.outdoor.tents"
    name: str  # Human-readable name
    confidence: float  # 0.0 to 1.0
    source: str  # "keyword", "vector", "exact"


class BrainTaxonomyClient:
    """
    Client for ContextBrain taxonomy operations.

    Modes:
    - 'db': Direct database connection (for dev/testing)
    - 'grpc': gRPC calls to Brain service (production) [TODO]
    """

    def __init__(self, mode: str = None):
        self.mode = mode or getattr(settings, "BRAIN_CLIENT_MODE", "db")
        self.brain_url = getattr(settings, "CONTEXT_BRAIN_URL", "localhost:50051")
        self.brain_db_url = getattr(settings, "BRAIN_DATABASE_URL", "")
        self.tenant_id = getattr(settings, "TENANT_ID", "default")
        self.embedding_model = getattr(settings, "EMBEDDING_MODEL", "nomic-embed-text")

    def search_taxonomy(
        self, domain: str, query: str, threshold: float = 0.8
    ) -> Optional[TaxonomyMatch]:
        """
        Search for a taxonomy term matching the query (sync wrapper).
        """
        import asyncio

        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # If we're in an async context, create a new thread
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor() as pool:
                    return pool.submit(
                        asyncio.run,
                        self._search_taxonomy_async(domain, query, threshold),
                    ).result()
            else:
                return asyncio.run(
                    self._search_taxonomy_async(domain, query, threshold)
                )
        except Exception as e:
            logger.error(f"Taxonomy search failed: {e}")
            return None

    async def _search_taxonomy_async(
        self, domain: str, query: str, threshold: float
    ) -> Optional[TaxonomyMatch]:
        """Async implementation of taxonomy search."""
        query_clean = query.strip().lower()

        if not self.brain_db_url:
            logger.warning("BRAIN_DATABASE_URL not configured")
            return None

        if not psycopg:
            logger.warning("psycopg not installed, cannot query Brain DB")
            return None

        async with await psycopg.AsyncConnection.connect(
            self.brain_db_url, row_factory=dict_row
        ) as conn:
            # 1. Exact keyword match (fastest, confidence=1.0)
            exact = await self._exact_match(conn, domain, query_clean)
            if exact:
                return exact

            # 2. Vector similarity search (requires embeddings)
            vector_match = await self._vector_search(
                conn, domain, query_clean, threshold
            )
            if vector_match:
                return vector_match

        return None

    async def _vector_search(
        self, conn, domain: str, query: str, threshold: float
    ) -> Optional[TaxonomyMatch]:
        """
        Vector similarity search using pgvector.

        Requires:
        - embedding column in catalog_taxonomy
        - Query embedding generated via Router or local model
        """
        # Get query embedding
        query_embedding = await self._get_embedding(query)
        if query_embedding is None:
            return None

        async with conn.cursor() as cur:
            # Cosine similarity: 1 - (a <=> b)
            await cur.execute(
                """
                SELECT path, name, 1 - (embedding <=> %s::vector) as similarity
                FROM catalog_taxonomy 
                WHERE tenant_id = %s AND domain = %s AND embedding IS NOT NULL
                ORDER BY similarity DESC
                LIMIT 1
            """,
                (query_embedding, self.tenant_id, domain),
            )

            row = await cur.fetchone()
            if row and row["similarity"] >= threshold:
                return TaxonomyMatch(
                    path=row["path"],
                    name=row["name"],
                    confidence=float(row["similarity"]),
                    source="vector",
                )
        return None

    async def _get_embedding(self, text: str) -> Optional[list]:
        """
        Generate embedding for text.

        Uses ContextRouter or falls back to local embedding model.
        """
        # Try ContextRouter first
        router_url = getattr(settings, "CONTEXT_ROUTER_URL", "")
        if router_url:
            try:
                import httpx

                async with httpx.AsyncClient() as client:
                    resp = await client.post(
                        f"{router_url}/v1/embeddings",
                        json={"input": text, "model": self.embedding_model},
                        timeout=10.0,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        return data["data"][0]["embedding"]
            except Exception as e:
                logger.debug(f"Router embedding failed: {e}")

        # TODO: Fallback to local sentence-transformers
        logger.debug("No embedding source available")
        return None

    async def _exact_match(
        self, conn, domain: str, query: str
    ) -> Optional[TaxonomyMatch]:
        """
        Search catalog_taxonomy by exact keyword match.

        SELECT path, name FROM catalog_taxonomy
        WHERE tenant_id = ? AND domain = ? AND ? = ANY(keywords)
        """
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT path, name 
                FROM catalog_taxonomy 
                WHERE tenant_id = %s AND domain = %s AND %s = ANY(keywords)
                LIMIT 1
            """,
                (self.tenant_id, domain, query),
            )

            row = await cur.fetchone()
            if row:
                return TaxonomyMatch(
                    path=row["path"], name=row["name"], confidence=1.0, source="keyword"
                )
        return None

    def create_pending_item(
        self, item_type: str, raw_value: str, context: Dict[str, Any]
    ) -> bool:
        """
        Add an unmatched item to gardener_pending queue (sync wrapper).
        """
        import asyncio

        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor() as pool:
                    return pool.submit(
                        asyncio.run,
                        self._create_pending_async(item_type, raw_value, context),
                    ).result()
            else:
                return asyncio.run(
                    self._create_pending_async(item_type, raw_value, context)
                )
        except Exception as e:
            logger.error(f"Failed to queue pending item: {e}")
            return False

    async def _create_pending_async(
        self, item_type: str, raw_value: str, context: dict
    ) -> bool:
        """Insert into gardener_pending table."""
        if not self.brain_db_url:
            logger.warning("BRAIN_DATABASE_URL not configured")
            return False

        if not psycopg:
            logger.warning("psycopg not installed")
            return False

        import json

        async with await psycopg.AsyncConnection.connect(self.brain_db_url) as conn:
            async with conn.cursor() as cur:
                # Check if already exists
                await cur.execute(
                    """
                    SELECT id FROM gardener_pending 
                    WHERE item_type = %s AND raw_value = %s AND status = 'pending'
                """,
                    (item_type, raw_value),
                )

                if await cur.fetchone():
                    logger.debug(f"Item already pending: {item_type}={raw_value}")
                    return True

                # Insert new
                await cur.execute(
                    """
                    INSERT INTO gardener_pending (item_type, raw_value, context, status)
                    VALUES (%s, %s, %s, 'pending')
                """,
                    (item_type, raw_value, json.dumps(context)),
                )

                await conn.commit()
                logger.info(f"Queued for Gardener: {item_type}='{raw_value}'")
                return True


# Singleton instance
_client: Optional[BrainTaxonomyClient] = None


def get_brain_client() -> BrainTaxonomyClient:
    """Get or create singleton BrainTaxonomyClient."""
    global _client
    if _client is None:
        _client = BrainTaxonomyClient()
    return _client
