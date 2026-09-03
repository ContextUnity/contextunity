"""Tests for RAG models, parity harness, and settings.

Zero-mock tests for:
- models.py: RetrievedDoc and Citation schema validation
- parity.py: _doc_key, _overlap, ParityConfig, should_run
- settings.py: RagRetrievalSettings defaults and validation
"""

from __future__ import annotations

import pytest

from contextunity.router.modules.retrieval.rag import document_key
from contextunity.router.modules.retrieval.rag.models import RetrievedDoc

# ═══════════════════════════════════════════════════════════════════════
# RetrievedDoc model
# ═══════════════════════════════════════════════════════════════════════


class TestRetrievedDoc:
    """Schema validation for RetrievedDoc Pydantic model."""

    def test_metadata_dict(self):
        doc = RetrievedDoc(
            source_type="book",
            content="test",
            metadata={"source": "brain", "collection": "default"},
        )
        assert doc.metadata["source"] == "brain"


# ═══════════════════════════════════════════════════════════════════════
# Citation model
# ═══════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════
# Parity harness — pure functions
# ═══════════════════════════════════════════════════════════════════════


class TestDocKey:
    """Public document_key creates stable dedup keys."""

    def test_fallback_hash_matches_canonical_golden_vector(self):
        doc = RetrievedDoc(
            source_type="book",
            title="Same title",
            content="Same content",
        )

        assert (
            document_key(doc) == "348343cfaf1900ada78459ceff0bd064ba1069d90b1acebe9f09d2fec939f4c2"
        )

    def test_url_precedence_and_whitespace_fallback_use_canonical_vector(self):
        fallback = RetrievedDoc(
            source_type="book",
            title="Same title",
            content="Same content",
        )
        whitespace_url = fallback.model_copy(update={"url": " \t\n "})
        preferred_url = fallback.model_copy(update={"url": "  https://example.com/page  "})

        assert (
            document_key(whitespace_url)
            == "348343cfaf1900ada78459ceff0bd064ba1069d90b1acebe9f09d2fec939f4c2"
        )
        assert document_key(whitespace_url) == document_key(fallback)
        assert document_key(preferred_url) == "https://example.com/page"

    def test_fallback_hash_supports_legacy_optional_title(self):
        doc = RetrievedDoc(source_type="unknown", title=None, content="legacy content")

        assert document_key(doc) == document_key(
            RetrievedDoc(source_type="unknown", content="legacy content")
        )


# ═══════════════════════════════════════════════════════════════════════
# RagRetrievalSettings — defaults
# ═══════════════════════════════════════════════════════════════════════


pytestmark = pytest.mark.ordinary
