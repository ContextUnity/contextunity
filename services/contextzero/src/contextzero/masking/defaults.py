"""Default PII entity rules for ContextZero.

Business-agnostic patterns that cover common PII types.
Projects can override these by passing a custom MaskingConfig
to ProxyService or ZeroServicer.

Usage:
    from contextzero.masking.defaults import DEFAULT_MASKING_CONFIG
"""

from __future__ import annotations

from contextzero.masking.config import EntityRule, MaskingConfig

# ── Ukrainian PII Patterns ────────────────────────────────────────

UKRAINIAN_NAME = EntityRule(
    entity_type="person",
    prefix="PER",
    # Прізвище Ім'я По-батькові (2 or 3 words, Cyrillic)
    pattern=r"[А-ЯІЇЄҐ][а-яіїєґ']{1,20}\s+[А-ЯІЇЄҐ][а-яіїєґ']{1,20}(?:\s+[А-ЯІЇЄҐ][а-яіїєґ']{1,20})?",
)

LATIN_NAME = EntityRule(
    entity_type="person",
    prefix="PER",
    pattern=r"[A-Z][a-z]{1,20}\s+[A-Z][a-z]{1,20}",
)

UKRAINIAN_PHONE = EntityRule(
    entity_type="phone",
    prefix="PHN",
    pattern=r"\+?380\d{9}",
)

INTERNATIONAL_PHONE = EntityRule(
    entity_type="phone",
    prefix="PHN",
    pattern=r"\+\d{10,13}",
)

EMAIL = EntityRule(
    entity_type="email",
    prefix="EML",
    pattern=r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
)

RNOKPP = EntityRule(
    entity_type="rnokpp",
    prefix="RNO",
    # Ukrainian national ID (РНОКПП) — exactly 10 digits
    pattern=r"\b\d{10}\b",
)

# ── Composed Configs ──────────────────────────────────────────────

ALL_TEXT_RULES: list[EntityRule] = [
    UKRAINIAN_NAME,
    LATIN_NAME,
    UKRAINIAN_PHONE,
    INTERNATIONAL_PHONE,
    EMAIL,
    RNOKPP,
]

DEFAULT_MASKING_CONFIG = MaskingConfig(
    text_entity_rules=ALL_TEXT_RULES,
)

__all__ = [
    "UKRAINIAN_NAME",
    "LATIN_NAME",
    "UKRAINIAN_PHONE",
    "INTERNATIONAL_PHONE",
    "EMAIL",
    "RNOKPP",
    "ALL_TEXT_RULES",
    "DEFAULT_MASKING_CONFIG",
]
