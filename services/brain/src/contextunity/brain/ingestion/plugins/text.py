"""Generic text/knowledge ingestion plugin."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str_list
from typing_extensions import override

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.core.types import StructData

from ..core.loaders import FileLoaderMixin, LoadedFile
from ..core.plugins import IngestionPlugin
from ..core.registry import register_plugin
from ..core.types import (
    KnowledgeStructData,
    RawData,
    ShadowRecord,
    TaxonomyEnrichmentResult,
)
from ..core.utils import (
    build_enriched_input_text,
    get_taxonomy_enrichment,
    load_taxonomy,
    normalize_ambiguous_unicode,
)
from ..settings import IngestionConfig
from ..utils.records import generate_id

logger = get_contextunit_logger(__name__)


@register_plugin("knowledge")
class TextPlugin(IngestionPlugin, FileLoaderMixin):
    """Load text files into knowledge records with retrieval enrichment.

    Each record includes filename and description in ``struct_data``.
    """

    @property
    @override
    def source_type(self) -> str:
        """Return the knowledge source type.

        Returns:
            str: Always ``knowledge``.
        """
        return "knowledge"

    @override
    def load(self, assets_path: str) -> list[RawData]:
        """Load text and Markdown files, normalizing ambiguous Unicode.

        Args:
            assets_path (str): Assets root resolved to this plugin's source directory.

        Returns:
            list[RawData]: Loaded content with filename stems as titles.
        """
        if not (source_dir := self._resolve_source_dir(assets_path)):
            return []

        def to_raw_data(loaded: LoadedFile) -> RawData:
            """Turn one loaded file into a knowledge source record.

            Args:
                loaded (LoadedFile): File content and path.

            Returns:
                RawData: Normalized content with a title metadata field.
            """
            return RawData(
                content=normalize_ambiguous_unicode(loaded.content),
                source_type="knowledge",
                metadata={"title": loaded.path.stem},
            )

        return [
            to_raw_data(f) for f in self._load_text_files(source_dir, extensions=(".txt", ".md"))
        ]

    @override
    def transform(
        self,
        data: list[RawData],
        enrichment_func: Callable[[str], TaxonomyEnrichmentResult],
        taxonomy_path: Path | None = None,
        config: IngestionConfig | None = None,
        **kwargs: object,
    ) -> list[ShadowRecord]:
        """Group paragraphs near 1000 characters and enrich each group.

        An individual paragraph may exceed the target size.

        Args:
            data (list[RawData]): Loaded knowledge source records.
            enrichment_func (Callable[[str], TaxonomyEnrichmentResult]): Taxonomy enrichment callback.
            taxonomy_path (Path | None): Required taxonomy file to load.
            config (IngestionConfig | None): Ingestion settings supplied by the pipeline.
            kwargs: Extra options supplied through the common plugin interface.

        Returns:
            list[ShadowRecord]: Enriched records in file and paragraph order.

        Raises:
            BrainValidationError: If a taxonomy path is not supplied.
        """
        shadow_records: list[ShadowRecord] = []

        _ = config, kwargs

        # Load taxonomy for term matching
        if taxonomy_path is None:
            raise BrainValidationError("TextPlugin.transform requires taxonomy_path")
        taxonomy = load_taxonomy(taxonomy_path)

        for raw in data:
            title = str(raw.metadata.get("title", "Knowledge"))

            # Chunk by paragraphs
            paragraphs = [p.strip() for p in raw.content.split("\n\n") if p.strip()]
            current_chunk = ""

            for para in paragraphs:
                if len(current_chunk) + len(para) > 1000 and current_chunk:
                    record = self._create_knowledge_record(
                        current_chunk,
                        title,
                        enrichment_func,
                        taxonomy,
                        initial_keywords=raw.metadata.get("keywords", []),
                    )
                    shadow_records.append(record)
                    current_chunk = para
                else:
                    current_chunk += "\n\n" + para if current_chunk else para

            # Handle remaining chunk
            if current_chunk:
                record = self._create_knowledge_record(
                    current_chunk,
                    title,
                    enrichment_func,
                    taxonomy,
                    initial_keywords=raw.metadata.get("keywords", []),
                )
                shadow_records.append(record)

        return shadow_records

    def _create_knowledge_record(
        self,
        chunk: str,
        title: str,
        enrichment_func: Callable[[str], TaxonomyEnrichmentResult],
        taxonomy: StructData | None,
        *,
        initial_keywords: list[str] | object | None = None,
    ) -> ShadowRecord:
        """Build an enriched knowledge record and short description.

        Args:
            chunk (str): Grouped paragraph text.
            title (str): Source filename stem.
            enrichment_func (Callable[[str], TaxonomyEnrichmentResult]): Taxonomy enrichment callback.
            taxonomy (StructData | None): Loaded taxonomy for direct keyword matches.
            initial_keywords: Optional source metadata normalized to a string
                list before it is combined with taxonomy keywords.

        Returns:
            ShadowRecord: Record with enriched input and filename metadata.
        """
        # Taxonomy enrichment
        taxonomy_keywords, summary, parent_categories = get_taxonomy_enrichment(
            text=chunk, enrichment_func=enrichment_func
        )

        # Extract taxonomy terms from content
        taxonomy_terms = self._extract_taxonomy_terms(chunk, taxonomy)

        # Combine metadata and taxonomy keywords, deduplicated.
        base: list[str] = as_str_list(initial_keywords)
        all_keywords: list[str] = list(dict.fromkeys([*base, *taxonomy_terms, *taxonomy_keywords]))[
            :15
        ]

        # Build input_text with natural language enrichment
        input_text = build_enriched_input_text(
            content=chunk,
            keywords=all_keywords,
            summary=summary,
            parent_categories=parent_categories,
        )

        record_id = generate_id(title, chunk[:50])

        # Generate a short description from enrichment or the first sentence.
        description = ""
        if summary and summary.strip():
            # Use enrichment summary if available.
            description = summary.strip()
            # Limit to ~150 chars for metadata
            if len(description) > 150:
                description = description[:147] + "..."
        else:
            # Fallback: first sentence or first 150 chars
            first_sentence = chunk.split(". ")[0].strip()
            if len(first_sentence) > 150:
                description = first_sentence[:147] + "..."
            else:
                description = first_sentence

        # struct_data with filename and description metadata
        struct_data: KnowledgeStructData = {
            "source_type": "knowledge",
            "filename": title,  # Original filename (without extension)
            "description": description,  # Short description of content
        }

        return ShadowRecord(
            id=record_id,
            input_text=input_text,
            struct_data=dict(struct_data) if struct_data else {},
            title=title,
            source_type="knowledge",
        )

    def _extract_taxonomy_terms(
        self,
        content: str,
        taxonomy: StructData | None,
    ) -> list[str]:
        """Rank taxonomy ``all_keywords`` by substring frequency.

        Args:
            content (str): Chunk text to search, case insensitively.
            taxonomy (StructData | None): Mapping containing ``all_keywords``.

        Returns:
            list[str]: Up to ten matching keywords ordered by frequency.
        """
        if not taxonomy:
            return []

        all_keywords = taxonomy.get("all_keywords", [])
        if not all_keywords or not isinstance(all_keywords, list):
            return []

        content_lower = content.lower()
        matches: list[tuple[str, int]] = []

        for keyword in all_keywords:
            if not isinstance(keyword, str):
                continue
            keyword_lower = keyword.lower()
            count = content_lower.count(keyword_lower)
            if count > 0:
                matches.append((keyword, count))

        # Sort by frequency, return top 10
        matches.sort(key=lambda x: x[1], reverse=True)
        return [m[0] for m in matches[:10]]
