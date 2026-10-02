"""Main Book transformer that orchestrates all book processing components."""

from __future__ import annotations

import re
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import (
    as_json_dict,
    as_json_dict_list,
    as_str,
    as_str_list,
    str_list_as_json,
)
from contextunity.core.types import JsonDict, JsonValue, is_object_list

from contextunity.brain.core import BrainConfig
from contextunity.brain.core.types import StructData

from .analyzer import BookAnalyzer
from .extractor import PDFExtractor
from .normalizer import ContentNormalizer

logger = get_contextunit_logger(__name__)


class BookTransformer:
    """Combine PDF extraction, normalization, heuristic analysis, and records."""

    def __init__(self, core_cfg: BrainConfig) -> None:
        """Create the extraction, normalization, and analysis components.

        Args:
            core_cfg (BrainConfig): Brain configuration passed to the analyzer.
        """
        self.core_cfg: BrainConfig = core_cfg
        self.extractor: PDFExtractor = PDFExtractor()
        self.normalizer: ContentNormalizer = ContentNormalizer()
        self.analyzer: BookAnalyzer = BookAnalyzer(core_cfg)

    def transform_pdf(self, pdf_path: Path) -> JsonDict:
        """Extract and analyze one PDF, returning an error payload on failure.

        Args:
            pdf_path (Path): PDF file to process.

        Returns:
            JsonDict: Text, chunks, analyses, table of contents, and metadata;
                an empty result with ``error`` if processing raises.
        """
        try:
            # Extract TOC
            toc = self.extractor.extract_toc(pdf_path)
            logger.info(f"Extracted {len(toc)} chapters from TOC")

            # Extract text
            raw_text = self.extractor.extract_text_with_pymupdf4llm(pdf_path)
            logger.info(f"Extracted {len(raw_text)} characters of text")

            # Normalize content
            cleaned_text = self.normalizer.clean_text(raw_text)
            normalized_text = self.normalizer.normalize_unicode(cleaned_text)

            # Split into chunks
            chunks = self.normalizer.split_into_chunks(normalized_text)

            # Analyze chunks
            analyses = self.analyzer.analyze_batch(chunks)

            # Chapter metadata is retained, but the analyzer emits one whole-book chunk.
            chapter_chunks = self.analyzer.chunk_by_chapters(normalized_text, toc)

            chapters_json: list[JsonValue] = list(toc)
            chapter_chunks_json: list[JsonValue] = list(chapter_chunks)

            return {
                "text": normalized_text,
                "chapters": chapters_json,
                "chunks": str_list_as_json(chunks),
                "analyses": list(analyses),
                "chapter_chunks": chapter_chunks_json,
                "metadata": {
                    "page_count": self.extractor.get_page_count(pdf_path),
                    "estimated_reading_time": self.analyzer.estimate_reading_time(normalized_text),
                    "chunk_count": len(chunks),
                },
            }

        except Exception as e:
            logger.error("Book transformation failed for %s: %s", pdf_path, e)
            return {
                "text": "",
                "chapters": [],
                "chunks": [],
                "analyses": [],
                "chapter_chunks": [],
                "metadata": {},
                "error": str(e),
            }

    def transform_multiple_pdfs(self, pdf_paths: list[Path]) -> list[JsonDict]:
        """Transform each PDF and derive a display title from its filename.

        Args:
            pdf_paths (list[Path]): PDF files to process in order.

        Returns:
            list[JsonDict]: One transformation result per file, each with ``book_title``.
        """
        results: list[JsonDict] = []

        for pdf_path in pdf_paths:
            logger.info("Processing book: %s", pdf_path.name)
            result = self.transform_pdf(pdf_path)
            # Keep metadata consistent with ingestion schema (reader expects book_title).
            book_title_raw = pdf_path.stem.replace("_", " ").replace("-", " ").strip()
            book_title_raw = re.sub(r"\s+", " ", book_title_raw)
            result["book_title"] = book_title_raw.title() if book_title_raw else pdf_path.stem
            results.append(result)

        return results

    def create_structured_records(
        self, transformation_result: JsonDict, taxonomy: StructData | None = None
    ) -> list[JsonDict]:
        """Create one ingestion record per text chunk with analysis metadata.

        Args:
            transformation_result (JsonDict): Result of a book transformation.
            taxonomy (StructData | None): Optional category list to match to chunks.

        Returns:
            list[JsonDict]: Records with content, chunk ID, source type, and metadata.
        """
        records: list[JsonDict] = []

        chunks = as_str_list(transformation_result.get("chunks"))
        analyses = as_json_dict_list(transformation_result.get("analyses"))
        metadata_base = as_json_dict(transformation_result.get("metadata"))

        for i, chunk in enumerate(chunks):
            analysis = analyses[i] if i < len(analyses) else {}
            record_metadata: JsonDict = dict(metadata_base)
            record_metadata["themes"] = str_list_as_json(as_str_list(analysis.get("themes")))
            record_metadata["topics"] = str_list_as_json(as_str_list(analysis.get("topics")))
            record_metadata["book_title"] = as_str(transformation_result.get("book_title"))
            record: JsonDict = {
                "content": chunk,
                "chunk_id": i,
                "source_type": "book",
                "metadata": record_metadata,
            }

            # Add taxonomy if available
            if taxonomy:
                record["taxonomy_categories"] = str_list_as_json(
                    self._map_to_taxonomy(chunk, taxonomy)
                )

            records.append(record)

        return records

    def _map_to_taxonomy(self, content: str, taxonomy: StructData) -> list[str]:
        """Match category names when any category word occurs in the content.

        Args:
            content (str): Chunk text to search, case insensitively.
            taxonomy (StructData): Mapping whose ``categories`` value is a list.

        Returns:
            list[str]: Matching string categories in input order.
        """
        categories_raw = taxonomy.get("categories", [])
        if not is_object_list(categories_raw):
            return []
        content_lower = content.lower()

        matched: list[str] = []
        for category_obj in categories_raw:
            category = category_obj if isinstance(category_obj, str) else ""
            if not category:
                continue
            category_lower = category.lower()
            if any(word in content_lower for word in category_lower.split()):
                matched.append(category)

        return matched
