"""Compatibility adapter for documentation source application contracts."""

from contextunity.forge.documentation.sources import (
    MAX_DISCOVERED_DOCS,
    MAX_DISCOVERY_ENTRIES,
    SERVICES,
    DiscoveredDoc,
    chunk_markdown,
    deterministic_chunk_id,
    discover_docs,
    sha256_text,
    validate_document_content,
    validate_document_source_path,
)

__all__ = [
    "MAX_DISCOVERED_DOCS",
    "MAX_DISCOVERY_ENTRIES",
    "SERVICES",
    "DiscoveredDoc",
    "chunk_markdown",
    "deterministic_chunk_id",
    "discover_docs",
    "sha256_text",
    "validate_document_content",
    "validate_document_source_path",
]
