"""Salted hashing for Shield admin tokens.

Admin tokens carry 256 bits of entropy, so offline brute force is already
infeasible; the salt removes the remaining hygiene gap (rainbow lookups,
identical-token equality leaks across rows). Legacy unsalted SHA-256 hex
hashes written before this module existed still verify.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

_ITERATIONS = 100_000
_PREFIX = "pbkdf2-sha256"


def hash_admin_token(token_str: str) -> str:
    """Hash an admin token with a random salt (PBKDF2-SHA256)."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", token_str.encode(), salt, _ITERATIONS)
    return f"{_PREFIX}${_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_admin_token_hash(token_str: str, stored: str) -> bool:
    """Constant-time check of a token against a stored hash (salted or legacy)."""
    if stored.startswith(_PREFIX + "$"):
        try:
            _, iterations_raw, salt_b64, digest_b64 = stored.split("$", 3)
            iterations = int(iterations_raw)
            salt = base64.b64decode(salt_b64)
            expected = base64.b64decode(digest_b64)
        except (ValueError, TypeError):
            return False
        actual = hashlib.pbkdf2_hmac("sha256", token_str.encode(), salt, iterations)
        return hmac.compare_digest(expected, actual)
    # Legacy rows: unsalted SHA-256 hex written before the salted scheme.
    legacy = hashlib.sha256(token_str.encode()).hexdigest()
    return hmac.compare_digest(stored, legacy)


__all__ = ["hash_admin_token", "verify_admin_token_hash"]
