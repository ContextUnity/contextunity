"""Encryption backends for real_value storage.

Even if the mapping database is compromised, real values
cannot be read without the encryption key.

Backends:
- EphemeralAES256Backend: production — AES-256-GCM with RAM-only keys
- FernetBackend: production (AES-128-CBC + HMAC-SHA256) — requires `cryptography`
- PlaintextBackend: development/testing ONLY
"""

from __future__ import annotations

import os
import time
import warnings
from typing import Protocol

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


class EncryptionBackend(Protocol):
    """Protocol for encryption backends."""

    def encrypt(self, plaintext: str) -> bytes: ...
    def decrypt(self, ciphertext: bytes) -> str: ...


class _AESGCMSeal(Protocol):
    """Narrow type for cryptography AESGCM (encrypt API)."""

    def encrypt(self, nonce: bytes, data: bytes, associated_data: bytes | None) -> bytes: ...
    def decrypt(self, nonce: bytes, data: bytes, associated_data: bytes | None) -> bytes: ...


class EphemeralAES256Backend:
    """AES-256-GCM encryption with ephemeral keys stored ONLY in RAM.

    Security properties:
    - Keys are generated via os.urandom (CSPRNG) and never written to disk
    - Each key has a TTL; after expiry a new key is generated
    - Old keys are retained in memory for decryption until garbage collected
    - Keys are 32 bytes (256 bits) for AES-256
    - Each encryption uses a unique 12-byte nonce (prepended to ciphertext)

    Usage:
        backend = EphemeralAES256Backend(key_ttl_seconds=3600)
        encrypted = backend.encrypt("sensitive data")
        decrypted = backend.decrypt(encrypted)  # "sensitive data"
    """

    # Wire format: key_id (4 bytes) + nonce (12 bytes) + ciphertext + tag (16 bytes)
    _KEY_ID_LEN = 4
    _NONCE_LEN = 12

    def __init__(self, key_ttl_seconds: int = 3600) -> None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        except ImportError as e:
            raise ImportError(
                "EphemeralAES256Backend requires `cryptography`. Install via: pip install cryptography"
            ) from e

        self._key_ttl = key_ttl_seconds
        # key_id (bytes) -> (AESGCM instance, created_at)
        self._keys: dict[bytes, tuple[_AESGCMSeal, float]] = {}
        self._active_key_id: bytes = b""
        self._rotate_key()

    def _rotate_key(self) -> None:
        """Generate a new AES-256 key. Old keys are kept for decryption."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        key = os.urandom(32)  # 256 bits — RAM only, never persisted
        key_id = os.urandom(self._KEY_ID_LEN)
        aesgcm = AESGCM(key)
        self._keys[key_id] = (aesgcm, time.monotonic())
        self._active_key_id = key_id

        # Purge keys older than 3x TTL (they can't decrypt anything useful)
        # Never purge the active key — even if TTL=0
        min_ttl = max(self._key_ttl, 1)  # floor at 1s to avoid self-purge
        cutoff = time.monotonic() - (min_ttl * 3)
        expired = [
            kid for kid, (_, ts) in self._keys.items() if ts < cutoff and kid != self._active_key_id
        ]
        for kid in expired:
            del self._keys[kid]

        logger.debug("Rotated ephemeral AES-256 key (active keys in RAM: %d)", len(self._keys))

    def _get_active_aesgcm(self) -> tuple[bytes, _AESGCMSeal]:
        """Get the currently active key, rotating if expired."""
        _, created_at = self._keys[self._active_key_id]
        if time.monotonic() - created_at > self._key_ttl:
            self._rotate_key()
        return self._active_key_id, self._keys[self._active_key_id][0]

    def encrypt(self, plaintext: str) -> bytes:
        """Encrypt plaintext with AES-256-GCM. Returns key_id + nonce + ciphertext."""
        key_id, aesgcm = self._get_active_aesgcm()
        nonce = os.urandom(self._NONCE_LEN)
        ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
        return key_id + nonce + ct

    def decrypt(self, ciphertext: bytes) -> str:
        """Decrypt ciphertext. Looks up key by key_id prefix."""
        if len(ciphertext) < self._KEY_ID_LEN + self._NONCE_LEN + 1:
            raise ValueError("Ciphertext too short")

        key_id = ciphertext[: self._KEY_ID_LEN]
        nonce = ciphertext[self._KEY_ID_LEN : self._KEY_ID_LEN + self._NONCE_LEN]
        ct = ciphertext[self._KEY_ID_LEN + self._NONCE_LEN :]

        entry = self._keys.get(key_id)
        if entry is None:
            raise ValueError(
                "Unknown key_id — the ephemeral key has been rotated out. "
                "This happens when encrypted data is older than 3x key_ttl."
            )
        aesgcm = entry[0]
        return aesgcm.decrypt(nonce, ct, None).decode("utf-8")

    def destroy_all_keys(self) -> None:
        """Wipe all keys from RAM. After this, NO decryption is possible."""
        self._keys.clear()
        self._active_key_id = b""
        logger.info("All ephemeral AES-256 keys destroyed")

    @property
    def active_key_count(self) -> int:
        """Number of keys currently held in RAM."""
        return len(self._keys)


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
            "PlaintextBackend provides NO encryption. Use EphemeralAES256Backend in production.",
            UserWarning,
            stacklevel=2,
        )

    def encrypt(self, plaintext: str) -> bytes:
        return plaintext.encode("utf-8")

    def decrypt(self, ciphertext: bytes) -> str:
        return ciphertext.decode("utf-8")


__all__ = [
    "EncryptionBackend",
    "EphemeralAES256Backend",
    "FernetBackend",
    "PlaintextBackend",
]
