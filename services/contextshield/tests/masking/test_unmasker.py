"""Tests for PIIUnmasker — token → real value restoration."""

import pytest

from contextshield.masking.config import EntityRule, MaskingConfig
from contextshield.masking.masker import PIIMasker
from contextshield.masking.store import MappingStore
from contextshield.masking.unmasker import PIIUnmasker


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
                pattern=r"[А-ЯІЇЄҐ][а-яіїєґ']+\s+[А-ЯІЇЄҐ]\.[А-ЯІЇЄҐ]\.",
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
        original = "Лікар Іванов О.П. оглянув хворого"
        masked = masker.mask_text(original)
        unmasked = unmasker.unmask_text(masked)
        assert unmasked == original

    def test_unmask_empty(self, unmasker):
        assert unmasker.unmask_text("") == ""

    def test_no_tokens_unchanged(self, unmasker):
        text = "Загальний текст без токенів"
        assert unmasker.unmask_text(text) == text


class TestDictUnmasking:
    """Unmask tokens in nested dicts."""

    def test_unmask_dict(self, store, unmasker):
        token = store.get_or_create_token("Іванов О.П.", "doctor", "DOC")
        data = {
            "name": token,
            "score": 42,
            "details": {"doctor": token},
        }
        result = unmasker.unmask_dict(data)
        assert result["name"] == "Іванов О.П."
        assert result["score"] == 42
        assert result["details"]["doctor"] == "Іванов О.П."

    def test_unmask_list(self, store, unmasker):
        token = store.get_or_create_token("Іванов О.П.", "doctor", "DOC")
        data = [{"name": token}, {"name": "plain"}]
        result = unmasker.unmask_list(data)
        assert result[0]["name"] == "Іванов О.П."
        assert result[1]["name"] == "plain"


class TestHasTokens:
    """Check if text contains tokens."""

    def test_has_tokens(self, store, unmasker):
        token = store.get_or_create_token("test", "doctor", "DOC")
        assert unmasker.has_tokens(f"text with {token}")
        assert not unmasker.has_tokens("text without tokens")
