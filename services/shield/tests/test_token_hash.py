"""Tests for salted admin-token hashing with legacy fallback."""

import hashlib

from contextunity.shield.token_hash import hash_admin_token, verify_admin_token_hash

TOKEN = "shield-admin:proj:c2VjcmV0LXRva2Vu"


def test_salted_hash_roundtrip():
    stored = hash_admin_token(TOKEN)
    assert stored.startswith("pbkdf2-sha256$")
    assert verify_admin_token_hash(TOKEN, stored) is True


def test_salted_hash_rejects_wrong_token():
    stored = hash_admin_token(TOKEN)
    assert verify_admin_token_hash("shield-admin:proj:other", stored) is False


def test_salts_are_unique_per_hash():
    assert hash_admin_token(TOKEN) != hash_admin_token(TOKEN)


def test_legacy_unsalted_sha256_still_verifies():
    legacy = hashlib.sha256(TOKEN.encode()).hexdigest()
    assert verify_admin_token_hash(TOKEN, legacy) is True
    assert verify_admin_token_hash("wrong", legacy) is False


def test_malformed_salted_hash_rejected():
    assert verify_admin_token_hash(TOKEN, "pbkdf2-sha256$bad") is False
    assert verify_admin_token_hash(TOKEN, "pbkdf2-sha256$x$y$z") is False
