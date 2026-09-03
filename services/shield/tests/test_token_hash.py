"""Tests for salted admin-token hashing with legacy fallback."""

import base64
import hashlib
from typing import Final

import pytest
from contextunity.shield import token_hash
from contextunity.shield.token_hash import hash_admin_token, verify_admin_token_hash

PBKDF2_PREFIX: Final[str] = "pbkdf2-sha256"
PBKDF2_ITERATIONS: Final[int] = 100_000
PBKDF2_MAX_ITERATIONS: Final[int] = 600_000
SALT_SIZE: Final[int] = 16
DIGEST_SIZE: Final[int] = 32
FIXED_SALT: Final[bytes] = b"fixed-test-salt!"
TOKEN: Final[str] = "shield-admin:proj:c2VjcmV0LXRva2Vu"
WRONG_TOKEN: Final[str] = "shield-admin:proj:other"


def _pbkdf2_record(salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", TOKEN.encode(), salt, iterations)
    return "$".join(
        (
            PBKDF2_PREFIX,
            str(iterations),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        )
    )


def test_salted_hash_format_has_unique_salt_and_no_plaintext() -> None:
    stored = hash_admin_token(TOKEN)
    second_stored = hash_admin_token(TOKEN)

    algorithm, iterations, salt, digest = stored.split("$")

    assert (algorithm, iterations) == (PBKDF2_PREFIX, str(PBKDF2_ITERATIONS))
    assert salt
    assert digest
    assert salt != second_stored.split("$")[2]
    assert TOKEN not in stored


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [(TOKEN, True), (WRONG_TOKEN, False)],
    ids=("correct-secret", "wrong-secret"),
)
def test_salted_hash_verifies_only_the_original_secret(candidate: str, expected: bool) -> None:
    stored = hash_admin_token(TOKEN)
    assert verify_admin_token_hash(candidate, stored) is expected


def test_valid_pbkdf2_record_verifies() -> None:
    stored = _pbkdf2_record(FIXED_SALT)

    assert verify_admin_token_hash(TOKEN, stored) is True
    assert verify_admin_token_hash(WRONG_TOKEN, stored) is False


def test_maximum_pbkdf2_iteration_record_verifies() -> None:
    stored = _pbkdf2_record(FIXED_SALT, PBKDF2_MAX_ITERATIONS)

    assert verify_admin_token_hash(TOKEN, stored) is True


def test_legacy_unsalted_sha256_still_verifies() -> None:
    legacy = hashlib.sha256(TOKEN.encode()).hexdigest()
    assert verify_admin_token_hash(TOKEN, legacy) is True
    assert verify_admin_token_hash("wrong", legacy) is False


def test_malformed_salted_hash_rejected() -> None:
    assert verify_admin_token_hash(TOKEN, f"{PBKDF2_PREFIX}$bad") is False
    assert verify_admin_token_hash(TOKEN, f"{PBKDF2_PREFIX}$x$y$z") is False


@pytest.mark.parametrize(
    "iterations_raw",
    ("0", "-1", "not-an-integer", "0100000", "+100000", "100000 ", "\u0661\u0660\u0660\u0660\u0660\u0660"),
    ids=("zero", "negative", "nonnumeric", "leading-zero", "plus", "whitespace", "unicode"),
)
def test_invalid_iteration_field_is_rejected_before_derivation(
    monkeypatch: pytest.MonkeyPatch, iterations_raw: str
) -> None:
    def derivation_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("invalid iteration field reached PBKDF2")

    monkeypatch.setattr(token_hash.hashlib, "pbkdf2_hmac", derivation_must_not_run)

    stored = f"{PBKDF2_PREFIX}${iterations_raw}$c2FsdA==$ZGlnZXN0"

    assert verify_admin_token_hash(TOKEN, stored) is False


def test_oversized_iteration_field_is_rejected_before_derivation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def derivation_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("oversized iteration field reached PBKDF2")

    monkeypatch.setattr(token_hash.hashlib, "pbkdf2_hmac", derivation_must_not_run)

    stored = f"{PBKDF2_PREFIX}${PBKDF2_MAX_ITERATIONS + 1}$c2FsdA==$ZGlnZXN0"

    assert verify_admin_token_hash(TOKEN, stored) is False


@pytest.mark.parametrize(
    ("salt_b64", "digest_b64"),
    (
        (base64.b64encode(b"s" * (SALT_SIZE + 3)).decode(), base64.b64encode(b"d" * DIGEST_SIZE).decode()),
        (base64.b64encode(b"s" * SALT_SIZE).decode(), base64.b64encode(b"d" * (DIGEST_SIZE + 2)).decode()),
    ),
    ids=("oversized-salt", "oversized-digest"),
)
def test_oversized_pbkdf2_fields_are_rejected_before_decode_and_derivation(
    monkeypatch: pytest.MonkeyPatch, salt_b64: str, digest_b64: str
) -> None:
    def decode_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("oversized PBKDF2 field reached Base64 decoding")

    def derivation_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("oversized PBKDF2 field reached PBKDF2")

    monkeypatch.setattr(token_hash.base64, "b64decode", decode_must_not_run)
    monkeypatch.setattr(token_hash.hashlib, "pbkdf2_hmac", derivation_must_not_run)

    stored = f"{PBKDF2_PREFIX}$1${salt_b64}${digest_b64}"
    maximum_length_record = f"{PBKDF2_PREFIX}${PBKDF2_MAX_ITERATIONS}${base64.b64encode(b's' * SALT_SIZE).decode()}${base64.b64encode(b'd' * DIGEST_SIZE).decode()}"

    assert len(stored) < len(maximum_length_record)
    assert verify_admin_token_hash(TOKEN, stored) is False


def test_oversized_pbkdf2_record_is_rejected_before_decode_and_derivation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def decode_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("oversized PBKDF2 record reached Base64 decoding")

    def derivation_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("oversized PBKDF2 record reached PBKDF2")

    monkeypatch.setattr(token_hash.base64, "b64decode", decode_must_not_run)
    monkeypatch.setattr(token_hash.hashlib, "pbkdf2_hmac", derivation_must_not_run)

    stored = f"{PBKDF2_PREFIX}${PBKDF2_MAX_ITERATIONS}${base64.b64encode(b's' * (SALT_SIZE + 3)).decode()}${base64.b64encode(b'd' * DIGEST_SIZE).decode()}"
    maximum_length_record = f"{PBKDF2_PREFIX}${PBKDF2_MAX_ITERATIONS}${base64.b64encode(b's' * SALT_SIZE).decode()}${base64.b64encode(b'd' * DIGEST_SIZE).decode()}"

    assert len(stored) > len(maximum_length_record)
    assert verify_admin_token_hash(TOKEN, stored) is False


@pytest.mark.parametrize(
    ("salt", "digest"),
    (
        (b"s" * (SALT_SIZE + 1), b"d" * DIGEST_SIZE),
        (b"s" * SALT_SIZE, b"d" * (DIGEST_SIZE + 1)),
    ),
    ids=("salt-byte-length", "digest-byte-length"),
)
def test_noncanonical_pbkdf2_component_byte_lengths_are_rejected_before_derivation(
    monkeypatch: pytest.MonkeyPatch, salt: bytes, digest: bytes
) -> None:
    def derivation_must_not_run(*args: object, **kwargs: object) -> bytes:
        pytest.fail("noncanonical PBKDF2 component reached PBKDF2")

    monkeypatch.setattr(token_hash.hashlib, "pbkdf2_hmac", derivation_must_not_run)

    stored = f"{PBKDF2_PREFIX}$1${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"

    assert verify_admin_token_hash(TOKEN, stored) is False


@pytest.mark.parametrize(
    "stored",
    (
        f"{PBKDF2_PREFIX}$0$c2FsdA==$ZGlnZXN0",
        f"{PBKDF2_PREFIX}$-1$c2FsdA==$ZGlnZXN0",
        f"{PBKDF2_PREFIX}$not-an-integer$c2FsdA==$ZGlnZXN0",
        f"{PBKDF2_PREFIX}${PBKDF2_ITERATIONS}$${_pbkdf2_record(b'').split('$')[3]}",
        f"{PBKDF2_PREFIX}${PBKDF2_ITERATIONS}$c2FsdA==$",
        f"{_pbkdf2_record(FIXED_SALT).replace('$Z', '$!Z', 1)}",
        f"{_pbkdf2_record(FIXED_SALT)}!",
    ),
    ids=(
        "zero-iterations",
        "negative-iterations",
        "noninteger-iterations",
        "empty-salt",
        "empty-digest",
        "invalid-salt-base64",
        "invalid-digest-base64",
    ),
)
def test_malformed_pbkdf2_records_fail_closed(stored: str) -> None:
    assert verify_admin_token_hash(TOKEN, stored) is False
