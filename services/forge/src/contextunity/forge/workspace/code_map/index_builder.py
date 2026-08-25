"""Compatibility facade for existing Code Map builder imports."""

from ..code_map_currentness import is_current
from .index_build import DEFAULT_DATABASE, CodeMapSourceChangedError, build, database_path
from .index_inventory import (
    FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY,
    FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY,
    PUBLICATION_COMMITMENT_METADATA_KEY,
    SEARCH_PROJECTION_COUNT_METADATA_KEY,
    SEARCH_PROJECTION_DIGEST_METADATA_KEY,
    SEMANTIC_INVENTORY_COUNTS_METADATA_KEY,
    SEMANTIC_INVENTORY_DIGEST_METADATA_KEY,
    canonical_schema_valid,
    counts,
    file_extraction_inventory,
    persisted_inventory_metadata_valid,
    persisted_semantic_inventory,
    publication_commitment,
    publication_commitment_valid,
    search_projection_inventory,
    search_projection_metadata_valid,
    semantic_inventory,
)
from .index_model import corpus_hash, discover_source_files

__all__ = [
    "DEFAULT_DATABASE",
    "CodeMapSourceChangedError",
    "FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY",
    "FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY",
    "PUBLICATION_COMMITMENT_METADATA_KEY",
    "SEARCH_PROJECTION_COUNT_METADATA_KEY",
    "SEARCH_PROJECTION_DIGEST_METADATA_KEY",
    "SEMANTIC_INVENTORY_COUNTS_METADATA_KEY",
    "SEMANTIC_INVENTORY_DIGEST_METADATA_KEY",
    "build",
    "canonical_schema_valid",
    "corpus_hash",
    "counts",
    "database_path",
    "discover_source_files",
    "file_extraction_inventory",
    "is_current",
    "persisted_inventory_metadata_valid",
    "persisted_semantic_inventory",
    "publication_commitment",
    "publication_commitment_valid",
    "search_projection_inventory",
    "search_projection_metadata_valid",
    "semantic_inventory",
]
