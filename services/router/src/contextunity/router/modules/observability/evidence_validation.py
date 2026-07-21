"""Shared bounded validators for Router runtime-evidence contracts."""

from __future__ import annotations

import re
from uuid import UUID

MAX_EVIDENCE_VALUE_LENGTH = 128
MAX_EVIDENCE_REFS = 64
MAX_EVIDENCE_TOTAL = 2**63 - 1

_CANONICAL_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}\Z")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}\Z")


def validate_collection_members(
    values: tuple[object, ...],
    expected_type: type[object],
    *,
    field_name: str,
) -> None:
    if not all(isinstance(value, expected_type) for value in values):
        raise ValueError(f"{field_name} contains an invalid evidence type")


def validate_canonical_identifier(value: str, *, field_name: str) -> str:
    """Validate a bounded identifier or closed reason code, never raw content."""
    if not value:
        raise ValueError(f"{field_name} must not be empty")
    if len(value) > MAX_EVIDENCE_VALUE_LENGTH or not _CANONICAL_IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field_name} must be a bounded canonical identifier")
    return value


def validate_evidence_total(value: object, *, field_name: str) -> int:
    """Validate a finite bounded non-negative evidence counter or total."""
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 0 <= value <= MAX_EVIDENCE_TOTAL
    ):
        raise ValueError(f"{field_name} must be a bounded non-negative integer")
    return value


def validate_uuid(value: object, *, field_name: str) -> None:
    if not isinstance(value, UUID):
        raise ValueError(f"{field_name} must be a UUID")
    if value.int == 0:
        raise ValueError(f"{field_name} must not be the nil UUID")


def validate_evidence_hash(value: str) -> None:
    if not _SHA256_HEX.fullmatch(value):
        raise ValueError("evidence hash must be a lowercase SHA-256 digest")


__all__ = [
    "MAX_EVIDENCE_REFS",
    "MAX_EVIDENCE_TOTAL",
    "MAX_EVIDENCE_VALUE_LENGTH",
    "validate_canonical_identifier",
    "validate_collection_members",
    "validate_evidence_hash",
    "validate_evidence_total",
    "validate_uuid",
]
