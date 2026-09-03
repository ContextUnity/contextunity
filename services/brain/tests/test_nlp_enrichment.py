"""Tests for NLP enrichment data classes and math utilities.

Zero-mock tests for EnrichmentResult methods and cosine similarity.
Extractor/classifier classes require ML models — integration scope.
"""

from __future__ import annotations

import sys
from inspect import signature
from types import ModuleType

import pytest
from contextunity.core.narrowing import as_json_dict, as_str_list

from contextunity.brain.modules.intelligence.ner import EntityExtractor
from contextunity.brain.service.nlp import (
    EnrichmentResult,
    Entity,
    ZeroShotClassifier,
)

# ═══════════════════════════════════════════════════════════════════
# EnrichmentResult.entity_map
# ═══════════════════════════════════════════════════════════════════


class TestEntityMap:
    """Group entities by label."""

    def test_groups_by_label(self):
        result = EnrichmentResult(
            entities=[
                Entity(text="Kyiv", label="GPE"),
                Entity(text="Apple", label="ORG"),
                Entity(text="London", label="GPE"),
            ]
        )
        em = result.entity_map
        assert em["GPE"] == ["Kyiv", "London"]
        assert em["ORG"] == ["Apple"]

    def test_empty_entities(self):
        assert EnrichmentResult().entity_map == {}

    def test_single_entity(self):
        result = EnrichmentResult(entities=[Entity(text="Bob", label="PERSON")])
        assert result.entity_map == {"PERSON": ["Bob"]}


# ═══════════════════════════════════════════════════════════════════
# EnrichmentResult.top_category
# ═══════════════════════════════════════════════════════════════════


class TestTopCategory:
    def test_returns_highest_scoring(self):
        result = EnrichmentResult(categories=[("commerce", 0.9), ("infra", 0.5)])
        assert result.top_category == "commerce"

    def test_empty_returns_none(self):
        assert EnrichmentResult().top_category is None


# ═══════════════════════════════════════════════════════════════════
# EnrichmentResult.to_metadata
# ═══════════════════════════════════════════════════════════════════


class TestToMetadata:
    def test_full_enrichment(self):
        result = EnrichmentResult(
            entities=[Entity(text="Kyiv", label="GPE")],
            topics=["vector search", "embeddings"],
            categories=[("commerce", 0.85), ("infra", 0.3)],
            language="en",
        )
        meta = result.to_metadata()
        assert meta["topics"] == ["vector search", "embeddings"]
        assert meta["category"] == "commerce"
        assert meta["language"] == "en"
        assert "entities_GPE" in meta
        assert "Kyiv" in as_str_list(meta.get("entities_GPE"))
        assert as_json_dict(meta.get("category_scores")).get("commerce") == 0.85

    def test_empty_enrichment(self):
        assert EnrichmentResult().to_metadata() == {}

    def test_deduplicates_entity_values(self):
        result = EnrichmentResult(
            entities=[
                Entity(text="Apple", label="ORG"),
                Entity(text="Apple", label="ORG", start=100, end=105),
            ]
        )
        meta = result.to_metadata()
        assert meta["entities_ORG"] == ["Apple"]


# ═══════════════════════════════════════════════════════════════════
# ZeroShotClassifier.classify
# ═══════════════════════════════════════════════════════════════════


class _Vector:
    def __init__(self, values: list[float]) -> None:
        self._values = values

    def tolist(self) -> list[float]:
        return self._values


class _SentenceTransformer:
    _vectors = {
        "same": [1.0, 0.0],
        "orthogonal": [0.0, 1.0],
        "opposite": [-1.0, 0.0],
        "zero": [0.0, 0.0],
    }

    def __init__(self, model_name: str) -> None:
        assert model_name == "test-only"

    def encode(self, sentences: list[str]) -> list[_Vector]:
        return [_Vector(self._vectors[sentence]) for sentence in sentences]


class _SentenceTransformersModule(ModuleType):
    SentenceTransformer = _SentenceTransformer


class TestZeroShotClassification:
    """Classify through the public boundary with a typed unavailable-model fake."""

    @pytest.mark.parametrize(
        ("text", "expected_labels", "expected_scores"),
        [
            ("same", ["same", "orthogonal", "opposite"], [1.0, 0.0, -1.0]),
            ("orthogonal", ["orthogonal", "same", "opposite"], [1.0, 0.0, 0.0]),
            ("opposite", ["opposite", "orthogonal", "same"], [1.0, 0.0, -1.0]),
            ("zero", ["same", "orthogonal", "opposite"], [0.0, 0.0, 0.0]),
        ],
    )
    def test_classify_scores_external_embeddings(
        self,
        monkeypatch: pytest.MonkeyPatch,
        text: str,
        expected_labels: list[str],
        expected_scores: list[float],
    ) -> None:
        monkeypatch.setitem(
            sys.modules,
            "sentence_transformers",
            _SentenceTransformersModule("sentence_transformers"),
        )

        result = ZeroShotClassifier(
            labels=["same", "orthogonal", "opposite"],
            embedding_model="test-only",
        ).classify(text, top_n=3, threshold=-1.0)

        assert [label for label, _ in result] == expected_labels
        assert [score for _, score in result] == expected_scores


@pytest.mark.asyncio
async def test_legacy_brain_ner_never_accepts_a_model_provider() -> None:
    """Brain enrichment stays local; Router owns every model-provider call."""
    assert "llm_provider" not in signature(EntityExtractor.extract).parameters

    entities = await EntityExtractor(default_mode="gateway").extract("SKU-ABC123")

    assert [(entity.text, entity.label) for entity in entities] == [("SKU-ABC123", "SKU")]
