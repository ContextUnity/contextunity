"""Tests for PIIUnmasker — token → real value restoration."""

import pytest
from contextunity.zero.masking.config import EntityRule, MaskingConfig
from contextunity.zero.masking.masker import PIIMasker
from contextunity.zero.masking.store import MappingStore
from contextunity.zero.masking.unmasker import PIIUnmasker


@pytest.fixture
def store():
    return MappingStore(session_id="unmask-test", db_path=":memory:")


@pytest.fixture
def masker(store):
    config = MaskingConfig(
        text_entity_rules=[
            EntityRule(
                entity_type="doctor",
                prefix="DOC",
                pattern=r"[A-Z][a-z']+\s+[A-Z]\.[A-Z]\.",
            ),
        ],
    )
    return PIIMasker(store=store, config=config)


@pytest.fixture
def unmasker(store):
    return PIIUnmasker(store=store)


class TestTextUnmasking:
    """Unmask tokens in text."""

    def test_unmask_roundtrip(self, masker, unmasker):
        original = "Doctor Smith J.D. performed an examination"
        masked = masker.mask_text(original)
        unmasked = unmasker.unmask_text(masked)
        assert unmasked == original

    def test_unmask_empty(self, unmasker):
        assert unmasker.unmask_text("") == ""

    def test_no_tokens_unchanged(self, unmasker):
        text = "General text without tokens"
        assert unmasker.unmask_text(text) == text


class TestDictUnmasking:
    """Unmask tokens in nested dicts."""

    def test_unmask_dict(self, store, unmasker):
        token = store.get_or_create_token("Smith J.D.", "doctor", "DOC")
        data = {
            "name": token,
            "score": 42,
            "details": {"doctor": token},
        }
        result = unmasker.unmask_dict(data)
        assert result["name"] == "Smith J.D."
        assert result["score"] == 42
        assert result["details"]["doctor"] == "Smith J.D."

    def test_unmask_list(self, store, unmasker):
        token = store.get_or_create_token("Smith J.D.", "doctor", "DOC")
        data = [{"name": token}, {"name": "plain"}]
        result = unmasker.unmask_list(data)
        assert result[0]["name"] == "Smith J.D."
        assert result[1]["name"] == "plain"


class TestHasTokens:
    """Check if text contains tokens."""

    def test_has_tokens(self, store, unmasker):
        token = store.get_or_create_token("test", "doctor", "DOC")
        assert unmasker.has_tokens(f"text with {token}")
        assert not unmasker.has_tokens("text without tokens")
