"""Tests for encryption backends."""

import pytest

from contextshield.masking.encryption import FernetBackend, PlaintextBackend


class TestFernetBackend:
    """Production encryption backend."""

    @pytest.fixture
    def backend(self):
        from cryptography.fernet import Fernet
        return FernetBackend(Fernet.generate_key())

    def test_encrypt_decrypt_roundtrip(self, backend):
        plaintext = "Іванов Олексій Петрович"
        encrypted = backend.encrypt(plaintext)
        decrypted = backend.decrypt(encrypted)
        assert decrypted == plaintext

    def test_encrypted_not_readable(self, backend):
        encrypted = backend.encrypt("Secret")
        assert b"Secret" not in encrypted

    def test_different_encryptions_differ(self, backend):
        e1 = backend.encrypt("same text")
        e2 = backend.encrypt("same text")
        # Fernet uses random IV, so same plaintext → different ciphertext
        assert e1 != e2

    def test_string_key(self):
        from cryptography.fernet import Fernet
        key = Fernet.generate_key().decode("utf-8")
        backend = FernetBackend(key)  # String key should work
        assert backend.decrypt(backend.encrypt("test")) == "test"

    def test_unicode(self, backend):
        text = "Тест кирилиці 🇺🇦 і спеціальних символів: <>&'\""
        assert backend.decrypt(backend.encrypt(text)) == text


class TestPlaintextBackend:
    """Dev/test backend — no real encryption."""

    def test_warning(self):
        with pytest.warns(UserWarning, match="NO encryption"):
            PlaintextBackend()

    def test_roundtrip(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            backend = PlaintextBackend()
        assert backend.decrypt(backend.encrypt("test")) == "test"

    def test_readable(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            backend = PlaintextBackend()
        encrypted = backend.encrypt("readable")
        assert encrypted == b"readable"
