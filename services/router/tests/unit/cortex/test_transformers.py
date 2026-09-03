"""Tests for transformer base, metadata, and keyphrase utilities.

Pure-function tests (no LLM calls):
- base.py: Transformer._with_provenance
- metadata.py: MetadataTransformer
- keyphrases.py: _normalize_phrase, KeyphraseConfig
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextUnit
from contextunity.core.types import is_object_dict

from contextunity.router.modules.transformers.base import Transformer
from contextunity.router.modules.transformers.keyphrases import KeyphraseTransformer
from contextunity.router.modules.transformers.metadata import MetadataTransformer

# ═══════════════════════════════════════════════════════════════════════
# Transformer base — _with_provenance
# ═══════════════════════════════════════════════════════════════════════


class TestTransformerProvenance:
    """Transformer._with_provenance appends step to provenance list."""

    def _make_transformer(self) -> Transformer:
        class Stub(Transformer):
            async def transform(self, unit: ContextUnit) -> ContextUnit:
                return unit

        return Stub()

    def test_appends_step(self):
        t = self._make_transformer()
        unit = ContextUnit(payload={"data": 1})
        result = t.with_provenance(unit, "step_1")
        assert "step_1" in result.provenance

    def test_multiple_steps(self):
        t = self._make_transformer()
        unit = ContextUnit(payload={})
        t.with_provenance(unit, "a")
        t.with_provenance(unit, "b")
        assert unit.provenance == ["a", "b"]


# ═══════════════════════════════════════════════════════════════════════
# MetadataTransformer
# ═══════════════════════════════════════════════════════════════════════


class TestMetadataTransformer:
    """MetadataTransformer normalizes payload and appends provenance."""

    @pytest.mark.asyncio
    async def test_dict_payload_preserved(self):
        t = MetadataTransformer()
        unit = ContextUnit(payload={"key": "value"})
        result = await t.transform(unit)
        assert result.payload == {"key": "value"}
        assert "metadata_mapper" in result.provenance

    @pytest.mark.asyncio
    async def test_empty_payload_stays_empty(self):
        t = MetadataTransformer()
        unit = ContextUnit(payload={})
        result = await t.transform(unit)
        assert result.payload == {}
        assert "metadata_mapper" in result.provenance


# ═══════════════════════════════════════════════════════════════════════
# Keyphrase utilities — _normalize_phrase, KeyphraseConfig
# ═══════════════════════════════════════════════════════════════════════


class TestKeyphraseTransformerConfigure:
    """KeyphraseTransformer.configure applies config overrides."""

    @pytest.mark.asyncio
    async def test_short_content_skipped(self):
        """Content < 20 chars → transform is a no-op."""
        t = KeyphraseTransformer()
        unit = ContextUnit(payload={"content": "short"})
        result = await t.transform(unit)
        payload = result.payload
        assert is_object_dict(payload)
        metadata = payload.get("metadata", {})
        assert is_object_dict(metadata)
        assert "keyphrases" not in metadata

    @pytest.mark.asyncio
    async def test_none_content_skipped(self):
        t = KeyphraseTransformer()
        unit = ContextUnit(payload={"content": None})
        result = await t.transform(unit)
        assert "keyphrases" in result.provenance


pytestmark = pytest.mark.ordinary
