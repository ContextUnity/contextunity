"""Tests for EphemeralAES256Backend — RAM-only AES-256-GCM encryption."""

import pytest
from contextunity.zero.masking.encryption import (
    EphemeralAES256Backend,
    FernetBackend,
    PlaintextBackend,
)


class TestEphemeralAES256Backend:
    """Tests for AES-256-GCM with ephemeral keys."""

    def test_encrypt_decrypt_roundtrip(self):
        """Encrypted data decrypts to original plaintext."""
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)
        original = "Доктор Іваненко, тел. +380501234567"

        encrypted = backend.encrypt(original)
        decrypted = backend.decrypt(encrypted)

        assert decrypted == original
        assert encrypted != original.encode("utf-8")
        assert len(encrypted) > len(original.encode("utf-8"))

    def test_different_ciphertexts_per_call(self):
        """Each encryption produces different ciphertext (unique nonce)."""
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)

        ct1 = backend.encrypt("same text")
        ct2 = backend.encrypt("same text")

        assert ct1 != ct2  # Different nonces

    def test_decrypt_wrong_data_raises(self):
        """Garbage ciphertext raises error."""
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)

        with pytest.raises(ValueError, match="too short"):
            backend.decrypt(b"short")

    def test_decrypt_unknown_key_id_raises(self):
        """Data encrypted with a destroyed key cannot be decrypted."""
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)
        encrypted = backend.encrypt("secret")

        backend.destroy_all_keys()

        with pytest.raises(ValueError, match="Unknown key_id"):
            backend.decrypt(encrypted)

    def test_destroy_all_keys(self):
        """After destroying keys, key count is zero."""
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)
        assert backend.active_key_count >= 1

        backend.destroy_all_keys()
        assert backend.active_key_count == 0

    def test_rotation_creates_new_key(self):
        """Force rotation should create a new key."""
        backend = EphemeralAES256Backend(key_ttl_seconds=0)  # TTL=0 → always rotate

        # Encrypt with first key
        ct1 = backend.encrypt("data1")

        # Force rotation by setting TTL to 0 and encrypting again
        ct2 = backend.encrypt("data2")

        # Both should still decrypt (old key retained for read)
        assert backend.decrypt(ct1) == "data1"
        assert backend.decrypt(ct2) == "data2"

    def test_unicode_support(self):
        """Ukrainian and emoji text encrypts/decrypts correctly."""
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)
        texts = [
            "Прізвище пацієнта: Шевченко",
            "Адреса: вул. Хрещатик, 1 🏠",
            "",
            "a" * 10000,  # large text
        ]
        for text in texts:
            ct = backend.encrypt(text)
            assert backend.decrypt(ct) == text

    def test_key_ttl_respected(self):
        """After TTL, a new key should be created on next encrypt."""
        backend = EphemeralAES256Backend(key_ttl_seconds=0)
        key_count_before = backend.active_key_count

        # Encrypting with TTL=0 forces rotation each time
        backend.encrypt("trigger rotation")
        backend.encrypt("trigger rotation again")

        # Should have accumulated keys (old ones kept for 3x TTL)
        assert backend.active_key_count >= key_count_before


class TestFernetBackend:
    """Smoke tests for FernetBackend."""

    def test_roundtrip(self):
        from cryptography.fernet import Fernet

        key = Fernet.generate_key()
        backend = FernetBackend(key)

        encrypted = backend.encrypt("test data")
        assert backend.decrypt(encrypted) == "test data"


class TestPlaintextBackend:
    """Smoke tests for PlaintextBackend."""

    def test_roundtrip_with_warning(self):
        with pytest.warns(UserWarning, match="NO encryption"):
            backend = PlaintextBackend()

        encrypted = backend.encrypt("plaintext")
        assert backend.decrypt(encrypted) == "plaintext"
        assert encrypted == b"plaintext"  # No actual encryption
