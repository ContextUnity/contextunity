"""Module providing Module docstring is missing capabilities."""

from __future__ import annotations

from typing import Protocol

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.search_cells import validate_cell_visibility
from contextunity.core.tenant_policy import canonical_cell_kind_for_tenant
from contextunity.core.types import JsonDict

from contextunity.brain.modules.intelligence.hub import IntelligenceHub
from contextunity.brain.storage.contracts import BrainStorageProtocol

logger = get_contextunit_logger(__name__)


class TextEmbedder(Protocol):
    async def embed_async(self, text: str) -> list[float]: ...


class IngestionService:
    """
    Handles the ETL pipeline for ingesting knowledge into contextunity.brain.

    Responsibilities:
    1. Parse raw content (text, markdown).
    2. Chunk content into semantic segments.
    3. Generate embeddings (delegated to models).
    4. Store in PostgresBrainStore (pgvector).
    """

    storage: BrainStorageProtocol
    intel: IntelligenceHub

    def __init__(self, storage: BrainStorageProtocol):
        """Initialize the modular ingestion pipeline.

        Args:
            storage (BrainStorageProtocol): The storage parameter.
        """
        self.storage = storage
        self.intel = IntelligenceHub()

    async def ingest_document(
        self,
        content: str,
        metadata: JsonDict,
        *,
        tenant_id: str,
        embedder: TextEmbedder | None = None,
        user_id: str | None = None,
        source_type: str | None = None,
    ) -> str:
        """Process and store one canonical text document.

        Args:
            content (str): Raw document text.
            metadata (JsonDict): Document metadata.
            embedder (TextEmbedder | None): Optional embedding provider.
            tenant_id (str): The tenant id parameter.
            user_id (str | None): The user id parameter.
            source_type (str | None): Canonical producer source type, or manual.

        Returns:
            str: The resulting string value.
        """
        return await self._ingest_text(
            content,
            metadata,
            embedder=embedder,
            tenant_id=tenant_id,
            user_id=user_id,
            source_type=source_type,
        )

    async def _ingest_text(
        self,
        content: str,
        metadata: JsonDict,
        *,
        tenant_id: str,
        embedder: TextEmbedder | None = None,
        user_id: str | None = None,
        source_type: str | None = None,
    ) -> str:
        # Enrichment step (The "Smart Brain" part)
        """ingest text.

        Args:
            content (str): The content parameter.
            metadata (JsonDict): The metadata parameter.
            embedder (TextEmbedder | None): Optional embedding provider.
            tenant_id (str): The tenant id parameter.
            user_id (str | None): The user id parameter.
            source_type (str | None): Canonical producer source type, or manual.

        Returns:
            str: The resulting string value.
        """
        enriched_metadata = await self._enrich_metadata(content, metadata)

        # Placeholder: Chunking logic would go here
        chunks = [content]

        doc_id = None
        for chunk in chunks:
            cell_metadata = dict(enriched_metadata)
            if embedder is not None:
                cell_metadata["embedding_enrichment"] = "pending"

            cell_kind = canonical_cell_kind_for_tenant(tenant_id)
            visibility = validate_cell_visibility(
                as_str(enriched_metadata.get("visibility")) or "tenant"
            )
            if cell_kind == "documentation" and visibility != "tenant":
                raise ValueError("_doc documentation cells require tenant ACL visibility")
            stored = await self.storage.upsert_cell(
                tenant_id=tenant_id,
                user_id=user_id,
                cell_kind=cell_kind,
                content=chunk,
                metadata=cell_metadata,
                source_type=source_type,
                source_ref=as_str(enriched_metadata.get("source_ref")) or None,
                confidence=0.8,
                visibility=visibility,
            )
            stored_id = stored.get("id")
            if not isinstance(stored_id, str):
                raise RuntimeError("Brain storage returned an invalid cell id")
            doc_id = stored_id
        return doc_id or "error"

    async def _enrich_metadata(self, content: str, metadata: JsonDict) -> JsonDict:
        """Run modular intelligence hub to enrich unit metadata.

        Args:
            content (str): The content parameter.
            metadata (JsonDict): The metadata parameter.

        Returns:
            JsonDict: Enriched metadata.
        """
        enriched: JsonDict = dict(metadata)

        # Run Hub: NER, Keywords, Keyphrases
        intel_data = await self.intel.enrich_content(content)
        enriched.update(
            {
                "entities": intel_data["entities"],
                "keyphrases": intel_data["keyphrases"],
                "keywords": intel_data["keywords"],
            }
        )

        return enriched
