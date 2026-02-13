"""Tests for MappingStore — encrypted PII ↔ token storage."""

import pytest

from contextshield.masking.store import MappingStore
from contextshield.masking.encryption import FernetBackend, PlaintextBackend


@pytest.fixture
def store():
    """In-memory store with plaintext backend for testing."""
    return MappingStore(session_id="test-session", db_path=":memory:")


@pytest.fixture
def encrypted_store():
    """In-memory store with Fernet encryption."""
    from cryptography.fernet import Fernet
    key = Fernet.generate_key()
    return MappingStore(
        session_id="test-encrypted",
        db_path=":memory:",
        encryption=FernetBackend(key),
    )


class TestConsistency:
    """Same input → same token within a session."""

    def test_same_value_same_token(self, store):
        t1 = store.get_or_create_token("Іванов О.П.", "doctor", "DOC")
        t2 = store.get_or_create_token("Іванов О.П.", "doctor", "DOC")
        assert t1 == t2

    def test_consistent_across_calls(self, store):
        tokens = [
            store.get_or_create_token("Іванов О.П.", "doctor", "DOC")
            for _ in range(10)
        ]
        assert len(set(tokens)) == 1


class TestUniqueness:
    """Different inputs → different tokens."""

    def test_different_values_different_tokens(self, store):
        t1 = store.get_or_create_token("Іванов О.П.", "doctor", "DOC")
        t2 = store.get_or_create_token("Петренко І.М.", "doctor", "DOC")
        assert t1 != t2

    def test_different_entity_types(self, store):
        t1 = store.get_or_create_token("12345", "patient", "PAT")
        t2 = store.get_or_create_token("12345", "episode", "EPI")
        # Different entity types → different entries (different prefixes too)
        assert t1 != t2


class TestTokenFormat:
    """Tokens match the expected format."""

    def test_token_has_prefix(self, store):
        token = store.get_or_create_token("test", "doctor", "DOC")
        assert token.startswith("DOC_")

    def test_token_hex_suffix(self, store):
        token = store.get_or_create_token("test", "doctor", "DOC")
        suffix = token.split("_", 1)[1]
        assert len(suffix) == 4  # random_hex default
        int(suffix, 16)  # Must be valid hex


class TestRoundtrip:
    """mask(x) → resolve(mask(x)) == x"""

    def test_resolve_token(self, store):
        token = store.get_or_create_token("Secret Value", "patient", "PAT")
        resolved = store.resolve_token(token)
        assert resolved == "Secret Value"

    def test_resolve_unknown_token(self, store):
        assert store.resolve_token("DOC_ffff") is None

    def test_resolve_all_in_text(self, store):
        t1 = store.get_or_create_token("Іванов", "doctor", "DOC")
        t2 = store.get_or_create_token("12345", "patient", "PAT")
        text = f"Лікар {t1} має пацієнта {t2}"
        resolved = store.resolve_all_tokens(text)
        assert "Іванов" in resolved
        assert "12345" in resolved
        assert "DOC_" not in resolved
        assert "PAT_" not in resolved


class TestSessionIsolation:
    """Different sessions cannot see each other's mappings."""

    def test_isolated_sessions(self):
        store_a = MappingStore(session_id="session-A", db_path=":memory:")
        store_b = MappingStore(session_id="session-B", db_path=":memory:")

        token_a = store_a.get_or_create_token("secret", "doctor", "DOC")
        assert store_b.resolve_token(token_a) is None

    def test_same_db_different_sessions(self, tmp_path):
        db_path = tmp_path / "shared.db"
        store_a = MappingStore(session_id="A", db_path=db_path)
        store_b = MappingStore(session_id="B", db_path=db_path)

        token = store_a.get_or_create_token("secret", "doctor", "DOC")
        assert store_a.resolve_token(token) == "secret"
        assert store_b.resolve_token(token) is None


class TestEncryption:
    """Encrypted storage prevents reading real values from DB."""

    def test_encrypted_roundtrip(self, encrypted_store):
        token = encrypted_store.get_or_create_token("Secret", "doctor", "DOC")
        resolved = encrypted_store.resolve_token(token)
        assert resolved == "Secret"

    def test_encrypted_value_not_plaintext(self, encrypted_store):
        encrypted_store.get_or_create_token("Secret", "doctor", "DOC")

        # Read raw from DB — value should NOT be plaintext
        row = encrypted_store._conn.execute(
            "SELECT real_value_enc FROM shield_identity_map LIMIT 1"
        ).fetchone()
        raw_bytes = row[0]
        assert raw_bytes != b"Secret"
        assert b"Secret" not in raw_bytes


class TestSessionStats:
    """Session statistics."""

    def test_stats(self, store):
        store.get_or_create_token("A", "doctor", "DOC")
        store.get_or_create_token("B", "doctor", "DOC")
        store.get_or_create_token("C", "patient", "PAT")

        stats = store.get_session_stats()
        assert stats["doctor"] == 2
        assert stats["patient"] == 1


class TestDestroySession:
    """Secure session cleanup."""

    def test_destroy(self, store):
        store.get_or_create_token("A", "doctor", "DOC")
        store.get_or_create_token("B", "patient", "PAT")
        assert store.get_session_stats()

        store.destroy_session()
        assert store.get_session_stats() == {}
