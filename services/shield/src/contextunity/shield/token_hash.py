"""Salted hashing for Shield admin tokens.

Admin tokens carry 256 bits of entropy, so offline brute force is already
infeasible; the salt removes the remaining hygiene gap (rainbow lookups,
identical-token equality leaks across rows). Legacy unsalted SHA-256 hex
hashes written before this module existed still verify.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os

_ITERATIONS = 100_000
# Limit untrusted persisted work to OWASP's PBKDF2-HMAC-SHA256 work factor.
# This preserves current 100,000-iteration records; higher costs require an
# explicit, reviewed change rather than letting a stored row consume CPU.
_MAX_ITERATIONS = 600_000
_PREFIX = "pbkdf2-sha256"
_SALT_SIZE = 16
_DIGEST_SIZE = 32
_SALT_B64_SIZE = 24
_DIGEST_B64_SIZE = 44
_MAX_RECORD_SIZE = len(_PREFIX) + 3 + len(str(_MAX_ITERATIONS)) + _SALT_B64_SIZE + _DIGEST_B64_SIZE


def hash_admin_token(token_str: str) -> str:
    """Hash an admin token with a random salt (PBKDF2-SHA256)."""
    salt = os.urandom(_SALT_SIZE)
    digest = hashlib.pbkdf2_hmac("sha256", token_str.encode(), salt, _ITERATIONS)
    return f"{_PREFIX}${_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_admin_token_hash(token_str: str, stored: str) -> bool:
    """Constant-time check of a token against a stored hash (salted or legacy)."""
    if stored.startswith(_PREFIX + "$"):
        try:
            if len(stored) > _MAX_RECORD_SIZE:
                return False
            prefix, iterations_raw, salt_b64, digest_b64 = stored.split("$")
            if (
                prefix != _PREFIX
                or not iterations_raw.isascii()
                or not iterations_raw.isdecimal()
                or len(salt_b64) != _SALT_B64_SIZE
                or len(digest_b64) != _DIGEST_B64_SIZE
            ):
                return False
            iterations = int(iterations_raw)
            if not 0 < iterations <= _MAX_ITERATIONS or iterations_raw != str(iterations):
                return False
            salt = base64.b64decode(salt_b64, validate=True)
            expected = base64.b64decode(digest_b64, validate=True)
            if (
                len(salt) != _SALT_SIZE
                or len(expected) != _DIGEST_SIZE
                or salt_b64 != base64.b64encode(salt).decode("ascii")
                or digest_b64 != base64.b64encode(expected).decode("ascii")
            ):
                return False
            actual = hashlib.pbkdf2_hmac("sha256", token_str.encode(), salt, iterations)
        except (ValueError, TypeError, OverflowError, binascii.Error):
            return False
        return hmac.compare_digest(expected, actual)
    # Legacy rows: unsalted SHA-256 hex written before the salted scheme.
    legacy = hashlib.sha256(token_str.encode()).hexdigest()
    return hmac.compare_digest(stored, legacy)


__all__ = ["hash_admin_token", "verify_admin_token_hash"]
