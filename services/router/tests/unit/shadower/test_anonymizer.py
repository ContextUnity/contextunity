"""Public Anonymizer privacy contracts."""

from __future__ import annotations

import pytest


class TestAnonymizer:
    """Verify the public text, dictionary, and session contracts."""

    def test_masks_email_with_exact_result_metadata(self) -> None:
        from contextunity.router.cortex.shadower.anonymizer import AnonymizationResult, Anonymizer
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule

        email_rule = EntityRule(
            entity_type="email",
            prefix="EML",
            pattern=r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        )
        store = MappingStore(session_id="test-anon", db_path=":memory:")
        anonymizer = Anonymizer(store=store, config=MaskingConfig(text_entity_rules=[email_rule]))

        result = anonymizer.anonymize("Contact john@example.com for info")

        assert isinstance(result, AnonymizationResult)
        assert result.text.startswith("Contact EML_")
        assert result.text.endswith(" for info")
        assert result.entities_masked == 1
        assert result.entity_types == {"EML"}
        assert result.was_modified
        store.close()

    def test_empty_text_returns_unmodified_result(self) -> None:
        from contextunity.router.cortex.shadower.anonymizer import AnonymizationResult, Anonymizer
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig

        store = MappingStore(session_id="test-empty", db_path=":memory:")
        anonymizer = Anonymizer(store=store, config=MaskingConfig())

        result = anonymizer.anonymize("")

        assert result == AnonymizationResult(text="", original_length=0, masked_length=0)
        assert not result.was_modified
        store.close()

    def test_deanonymize_roundtrips_masked_phone(self) -> None:
        from contextunity.router.cortex.shadower.anonymizer import Anonymizer
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule

        config = MaskingConfig(
            text_entity_rules=[
                EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}")
            ],
        )
        store = MappingStore(session_id="test-deanon", db_path=":memory:")
        anonymizer = Anonymizer(store=store, config=config)

        original = "Call +380991234567"
        assert anonymizer.deanonymize(anonymizer.anonymize(original).text) == original
        store.close()

    def test_masks_dict_values_without_changing_unruled_values(self) -> None:
        from contextunity.router.cortex.shadower.anonymizer import Anonymizer
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule

        config = MaskingConfig(
            column_rules={"name": EntityRule(entity_type="person", prefix="PER")},
        )
        store = MappingStore(session_id="test-dict", db_path=":memory:")
        anonymizer = Anonymizer(store=store, config=config)

        result = anonymizer.anonymize_dict({"name": "John Doe", "age": 30})

        assert isinstance(result["name"], str)
        assert result["name"].startswith("PER_")
        assert result["age"] == 30
        store.close()

    def test_stats_count_calls_entities_and_no_match(self) -> None:
        from contextunity.router.cortex.shadower.anonymizer import Anonymizer
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule

        email_rule = EntityRule(entity_type="email", prefix="EML", pattern=r"\w+@\w+\.\w+")
        store = MappingStore(session_id="test-stats", db_path=":memory:")
        anonymizer = Anonymizer(store=store, config=MaskingConfig(text_entity_rules=[email_rule]))

        anonymizer.anonymize("test@example.com")
        anonymizer.anonymize("other@example.com")
        unmodified = anonymizer.anonymize("no contact details")

        assert not unmodified.was_modified
        assert anonymizer.get_stats() == {
            "anonymize_calls": 3,
            "deanonymize_calls": 0,
            "entities_total": 2,
        }
        store.close()

    def test_reset_clears_mappings_and_stats(self) -> None:
        from contextunity.router.cortex.shadower.anonymizer import Anonymizer
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule

        email_rule = EntityRule(entity_type="email", prefix="EML", pattern=r"\w+@\w+\.\w+")
        store = MappingStore(session_id="test-reset", db_path=":memory:")
        anonymizer = Anonymizer(store=store, config=MaskingConfig(text_entity_rules=[email_rule]))

        masked = anonymizer.anonymize("test@example.com").text
        anonymizer.reset()

        assert anonymizer.deanonymize(masked) == masked
        assert anonymizer.get_stats() == {
            "anonymize_calls": 0,
            "deanonymize_calls": 1,
            "entities_total": 0,
        }
        store.close()


pytestmark = pytest.mark.ordinary
