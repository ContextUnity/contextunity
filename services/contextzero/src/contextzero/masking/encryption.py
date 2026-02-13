"""Encryption backends for real_value storage.

Even if the mapping database is compromised, real values
cannot be read without the encryption key.

Backends:
- FernetBackend: production (AES-128-CBC + HMAC-SHA256) — requires `cryptography`
- PlaintextBackend: development/testing ONLY
"""

from __future__ import annotations

import logging
import warnings
from typing import Protocol

logger = logging.getLogger(__name__)


class EncryptionBackend(Protocol):
    """Protocol for encryption backends."""

    def encrypt(self, plaintext: str) -> bytes: ...
    def decrypt(self, ciphertext: bytes) -> str: ...


class FernetBackend:
    """Production encryption using cryptography.fernet.

    Key must be a URL-safe base64-encoded 32-byte key.
    Generate with: Fernet.generate_key()
    """

    def __init__(self, key: str | bytes) -> None:
        from cryptography.fernet import Fernet

        if isinstance(key, str):
            key = key.encode("utf-8")
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> str:
        return self._fernet.decrypt(ciphertext).decode("utf-8")


class PlaintextBackend:
    """Development/testing only — NO real encryption.

    Raises a warning on instantiation.
    """

    def __init__(self) -> None:
        warnings.warn(
            "PlaintextBackend provides NO encryption. Use FernetBackend in production.",
            UserWarning,
            stacklevel=2,
        )

    def encrypt(self, plaintext: str) -> bytes:
        return plaintext.encode("utf-8")

    def decrypt(self, ciphertext: bytes) -> str:
        return ciphertext.decode("utf-8")
