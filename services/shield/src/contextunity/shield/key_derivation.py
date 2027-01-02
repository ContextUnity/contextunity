"""Derive one key per Shield encryption purpose from ``SHIELD_MASTER_KEY``.

The master key is HKDF-SHA256 input only: no value is encrypted or digested with it
directly. Each purpose carries its own key version, so a purpose rotates alone.
"""

from __future__ import annotations

import base64
from enum import StrEnum

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .exceptions import ShieldValidationError

_KEY_BYTES = 32


class KeyPurpose(StrEnum):
    """Encryption domains that never share a key. Values are persisted in HKDF labels."""

    SECRET_STORE = "secret-store"
    TRACE_ARTIFACT = "trace-artifact"
    SESSION_MATERIAL = "session-material"


def validate_canonical_master_key(master_key: str) -> bytes:
    """Return the 32 key bytes of a canonical urlsafe base64 master key.

    Raises:
        ShieldValidationError: If the key is empty, has another length, or is a
            non-canonical spelling (extra padding, whitespace, other alphabet).
    """
    try:
        encoded = master_key.encode("ascii")
        decoded = base64.b64decode(encoded, altchars=b"-_", validate=True)
    except ValueError as exc:
        raise ShieldValidationError("SHIELD_MASTER_KEY is not a valid Fernet key: not urlsafe base64") from exc
    if len(decoded) != _KEY_BYTES or base64.urlsafe_b64encode(decoded) != encoded:
        raise ShieldValidationError("SHIELD_MASTER_KEY is not a valid Fernet key: not 32 canonically encoded bytes")
    return decoded


def validate_key_version(purpose: KeyPurpose, key_version: int) -> None:
    """Require a positive key version, also where no master key is set and nothing is derived.

    Raises:
        ShieldValidationError: If the version is below 1.
    """
    if key_version < 1:
        raise ShieldValidationError(f"{purpose} key version must be a positive integer")


def _derive(master_key: str, purpose: KeyPurpose, use: str, key_version: int) -> bytes:
    validate_key_version(purpose, key_version)
    # Changing this label makes every stored ciphertext unreadable.
    info = f"contextunity.shield/{purpose}/{use}/v{key_version}".encode("ascii")
    return HKDF(algorithm=SHA256(), length=_KEY_BYTES, salt=None, info=info).derive(
        validate_canonical_master_key(master_key)
    )


def derive_purpose_fernet(master_key: str, purpose: KeyPurpose, *, key_version: int = 1) -> Fernet:
    """Build the cipher of one purpose and key version.

    Raises:
        ShieldValidationError: If the master key or the key version is invalid.
    """
    return Fernet(base64.urlsafe_b64encode(_derive(master_key, purpose, "fernet", key_version)))


def derive_purpose_digest_key(master_key: str, purpose: KeyPurpose, *, key_version: int = 1) -> str:
    """Return the hex HMAC key of one purpose, independent of its cipher key.

    Raises:
        ShieldValidationError: If the master key or the key version is invalid.
    """
    return _derive(master_key, purpose, "digest", key_version).hex()


__all__ = [
    "KeyPurpose",
    "derive_purpose_digest_key",
    "derive_purpose_fernet",
    "validate_canonical_master_key",
    "validate_key_version",
]
