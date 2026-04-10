"""Tests for the Anonymizer pipeline."""

from contextunity.zero.anonymizer import AnonymizationResult, Anonymizer
from contextunity.zero.masking import EntityRule, MappingStore, MaskingConfig


def _make_anonymizer(rules: list[EntityRule] | None = None) -> Anonymizer:
    """Create an Anonymizer with optional text rules."""
    store = MappingStore(session_id="test-session")
    config = MaskingConfig(text_entity_rules=rules or [])
    return Anonymizer(store=store, config=config)


class TestAnonymizerBasic:
    """Test basic anonymize/deanonymize."""

    def test_empty_text(self):
        """Empty text returns empty result."""
        anon = _make_anonymizer()
        result = anon.anonymize("")
        assert result.text == ""
        assert result.entities_masked == 0
        assert result.was_modified is False

    def test_no_rules_passthrough(self):
        """Without rules, text passes through unchanged."""
        anon = _make_anonymizer()
        result = anon.anonymize("Hello world")
        assert result.text == "Hello world"
        assert result.was_modified is False

    def test_mask_and_unmask_roundtrip(self):
        """Text with PII should be masked and then restored."""
        rules = [
            EntityRule(
                entity_type="phone",
                prefix="PHN",
                pattern=r"\+380\d{9}",
            ),
        ]
        anon = _make_anonymizer(rules)

        original = "Телефон: +380501234567"
        result = anon.anonymize(original)

        # Should have masked the phone number
        assert "+380501234567" not in result.text
        assert "PHN_" in result.text
        assert result.was_modified is True
        assert result.entities_masked == 1
        assert "PHN" in result.entity_types

        # Deanonymize should restore
        restored = anon.deanonymize(result.text)
        assert "+380501234567" in restored

    def test_multiple_entities(self):
        """Multiple PII entities in same text."""
        rules = [
            EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
            EntityRule(entity_type="email", prefix="EML", pattern=r"[\w.]+@[\w.]+\.\w+"),
        ]
        anon = _make_anonymizer(rules)

        result = anon.anonymize("Контакт: +380501234567, test@example.com")

        assert "+380501234567" not in result.text
        assert "test@example.com" not in result.text
        assert "PHN_" in result.text
        assert "EML_" in result.text
        assert result.entities_masked == 2

    def test_consistent_masking(self):
        """Same value always maps to same token."""
        rules = [
            EntityRule(entity_type="name", prefix="NM", pattern=r"Іваненко"),
        ]
        anon = _make_anonymizer(rules)

        result1 = anon.anonymize("Доктор Іваненко")
        result2 = anon.anonymize("Пацієнт записаний до Іваненко")

        # Should use the same token
        import re

        tokens1 = re.findall(r"NM_[0-9a-f]+", result1.text)
        tokens2 = re.findall(r"NM_[0-9a-f]+", result2.text)
        assert tokens1[0] == tokens2[0]


class TestAnonymizerStats:
    """Test anonymization statistics."""

    def test_stats_tracking(self):
        """Stats should track calls and entity counts."""
        rules = [
            EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
        ]
        anon = _make_anonymizer(rules)

        anon.anonymize("Телефон: +380501234567")
        anon.deanonymize("PHN_1234")

        stats = anon.get_stats()
        assert stats["anonymize_calls"] == 1
        assert stats["deanonymize_calls"] == 1

    def test_reset_clears_everything(self):
        """Reset should clear mappings and stats."""
        rules = [
            EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
        ]
        anon = _make_anonymizer(rules)

        anon.anonymize("Телефон: +380501234567")
        anon.reset()

        stats = anon.get_stats()
        assert stats["anonymize_calls"] == 0
        assert stats["entities_total"] == 0


class TestAnonymizationResult:
    """Test AnonymizationResult dataclass."""

    def test_was_modified_true(self):
        result = AnonymizationResult(text="masked", entities_masked=1)
        assert result.was_modified is True

    def test_was_modified_false(self):
        result = AnonymizationResult(text="original", entities_masked=0)
        assert result.was_modified is False
