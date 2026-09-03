"""Public masking, storage, scanning, and encryption contracts."""

from __future__ import annotations

import pytest


class TestMaskingCoreFunctionality:
    """Verify typed public privacy seams."""

    def test_random_hex_tokens_have_prefix_shape_and_uniqueness(self) -> None:
        from contextunity.router.cortex.shadower.masking.tokens import TokenGenerator

        generator = TokenGenerator(style="random_hex")

        first = generator.generate("DOC")
        second = generator.generate("DOC")

        assert first.startswith("DOC_")
        assert len(first) == 8
        assert first != second

    def test_sqlite_mapping_is_consistent_and_resolves_roundtrip(self) -> None:
        from contextunity.router.cortex.shadower.masking.store import MappingStore

        store = MappingStore(
            session_id="test-session", db_path=":memory:", token_style="sequential"
        )

        token = store.get_or_create_token("John Doe", "doctor", "DOC")

        assert token == "DOC_0001"
        assert store.get_or_create_token("John Doe", "doctor", "DOC") == token
        assert store.resolve_token(token) == "John Doe"
        store.close()

    def test_sqlite_stats_count_distinct_entity_values(self) -> None:
        from contextunity.router.cortex.shadower.masking.store import MappingStore

        store = MappingStore(session_id="stats-session", db_path=":memory:")
        store.get_or_create_token("Alice", "doctor", "DOC")
        store.get_or_create_token("Bob", "doctor", "DOC")
        store.get_or_create_token("x@y.z", "email", "EML")

        assert store.get_session_stats() == {"doctor": 2, "email": 1}
        store.close()

    def test_masker_replaces_email_and_leaves_plain_text(self) -> None:
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule
        from contextunity.router.cortex.shadower.masking.masker import PIIMasker

        email_rule = EntityRule(
            entity_type="email",
            prefix="EML",
            pattern=r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        )
        store = MappingStore(session_id="test-masker", db_path=":memory:")
        masker = PIIMasker(store=store, config=MaskingConfig(text_entity_rules=[email_rule]))

        assert masker.mask_text("Contact john@example.com for details").startswith("Contact EML_")
        assert masker.mask_text("No contact details") == "No contact details"
        store.close()

    def test_unmasker_roundtrips_and_leaves_unknown_tokens(self) -> None:
        from contextunity.router.cortex.shadower.masking import MappingStore, MaskingConfig
        from contextunity.router.cortex.shadower.masking.config import EntityRule
        from contextunity.router.cortex.shadower.masking.masker import PIIMasker
        from contextunity.router.cortex.shadower.masking.unmasker import PIIUnmasker

        config = MaskingConfig(
            text_entity_rules=[
                EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}")
            ],
        )
        store = MappingStore(session_id="test-unmasker", db_path=":memory:")
        masker = PIIMasker(store=store, config=config)
        unmasker = PIIUnmasker(store=store)

        original = "Call +380991234567 for info"
        assert unmasker.unmask_text(masker.mask_text(original)) == original
        assert unmasker.unmask_text("Unknown PHN_dead remains") == "Unknown PHN_dead remains"
        store.close()

    def test_ephemeral_aes_roundtrip(self) -> None:
        from contextunity.router.cortex.shadower.masking.encryption import EphemeralAES256Backend

        backend = EphemeralAES256Backend(key_ttl_seconds=60)

        assert backend.decrypt(backend.encrypt("sensitive data")) == "sensitive data"

    def test_ephemeral_aes_rejects_tampered_ciphertext_and_wiped_keys(self) -> None:
        import pytest
        from cryptography.exceptions import InvalidTag

        from contextunity.router.core.exceptions import RouterPIIError
        from contextunity.router.cortex.shadower.masking.encryption import EphemeralAES256Backend

        backend = EphemeralAES256Backend(key_ttl_seconds=60)
        encrypted = backend.encrypt("sensitive data")
        tampered = encrypted[:-1] + bytes([encrypted[-1] ^ 1])

        with pytest.raises(InvalidTag):
            backend.decrypt(tampered)

        backend.destroy_all_keys()
        assert backend.active_key_count == 0
        with pytest.raises(RouterPIIError, match="Unknown key_id"):
            backend.decrypt(encrypted)

    def test_scanner_reports_exact_known_value_and_no_match(self) -> None:
        import hashlib

        from contextunity.router.cortex.shadower.masking.scanner import PostMaskScanner

        known = hashlib.sha256("John".encode()).hexdigest()
        scanner = PostMaskScanner(known_values_hashes={known})

        leaks = scanner.scan_text("The doctor John prescribed medicine", source="response")

        assert [(leak.column, leak.row, leak.leak_type, leak.value_preview) for leak in leaks] == [
            ("response", 2, "known_value", "John"),
        ]
        assert scanner.scan_text("The doctor Jane prescribed medicine") == []

    def test_default_yaml_rules_include_person_phone_and_email(self) -> None:
        from contextunity.router.cortex.shadower.masking.defaults import DEFAULT_MASKING_CONFIG

        entity_types = {rule.entity_type for rule in DEFAULT_MASKING_CONFIG.text_entity_rules}

        assert {"person", "phone", "email"} <= entity_types


pytestmark = pytest.mark.ordinary
