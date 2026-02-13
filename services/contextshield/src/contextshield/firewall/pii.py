"""PII detection validator — detect PII in prompts before LLM processing.

Unlike contextzero.masking (which masks/replaces PII), this validator
DETECTS PII and produces a block/allow decision. It answers the question:
"Should this request be allowed to proceed?"

Two strategies:
1. Pattern-based: fast regex matching (~0.1ms)
2. Presidio-based: ML entity recognition (requires presidio, ~5ms)

Integration with ContextZero:
    Shield DETECTS → Zero MASKS → LLM processes → Zero UNMASKS

Usage:
    from contextshield.firewall.pii import PIIValidator

    validator = PIIValidator(strategy="pattern")
    result = validator.check("My SSN is 123-45-6789")
    # result.passed == False, reason="PII detected: ssn"
"""

from __future__ import annotations

import re
import logging
from typing import Literal

from contextshield.firewall.validators import Severity, ValidatorResult

logger = logging.getLogger(__name__)


# ── Pattern-Based PII Detection ──────────────────────────────────

_PII_PATTERNS: list[tuple[str, str, Severity]] = [
    # Ukrainian IPN (taxpayer ID) — 10 digits
    (r"\b\d{10}\b", "ipn", Severity.HIGH),
    # Ukrainian passport (two letters + 6 digits)
    (r"\b[А-ЯІЇЄҐA-Z]{2}\d{6}\b", "passport", Severity.HIGH),
    # Phone numbers (Ukrainian +380, international)
    (
        r"\+?\d{1,3}[-.\s]?\(?\d{2,3}\)?[-.\s]?\d{3}[-.\s]?\d{2}[-.\s]?\d{2}\b",
        "phone",
        Severity.MEDIUM,
    ),
    # Email addresses
    (r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b", "email", Severity.MEDIUM),
    # Credit card numbers (Visa, Mastercard, etc.)
    (
        r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13})\b",
        "credit_card",
        Severity.CRITICAL,
    ),
    # IBAN (international bank account, UA-specific or general)
    (r"\b[A-Z]{2}\d{2}[A-Z0-9]{4}\d{7}([A-Z0-9]?){0,16}\b", "iban", Severity.HIGH),
    # SSN (US-style, for completeness)
    (r"\b\d{3}-\d{2}-\d{4}\b", "ssn", Severity.CRITICAL),
    # Date of birth patterns (DD.MM.YYYY or DD/MM/YYYY)
    (
        r"\b(?:0[1-9]|[12][0-9]|3[01])[./](?:0[1-9]|1[0-2])[./](?:19|20)\d{2}\b",
        "date_of_birth",
        Severity.MEDIUM,
    ),
    # IP addresses (IPv4)
    (
        r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b",
        "ip_address",
        Severity.LOW,
    ),
]

_COMPILED_PII = [
    (re.compile(p, re.UNICODE), name, sev) for p, name, sev in _PII_PATTERNS
]


class PIIValidator:
    """Detect PII in user input.

    This is a firewall validator that blocks requests containing PII.
    For PII masking (replacement), use contextzero.masking.

    Args:
        strategy: Detection strategy — "pattern" (fast) or "presidio" (ML).
        language: Language for Presidio analysis.
        block_on_detection: If True, detection means block (passed=False).
        min_severity: Minimum severity to trigger detection.
        entity_denylist: PII types to block (None = block all).
        entity_allowlist: PII types to allow (overrides denylist).
    """

    name = "pii"

    def __init__(
        self,
        *,
        strategy: Literal["pattern", "presidio", "both"] = "pattern",
        language: str = "uk",
        block_on_detection: bool = True,
        min_severity: Severity = Severity.MEDIUM,
        entity_denylist: set[str] | None = None,
        entity_allowlist: set[str] | None = None,
    ) -> None:
        self._strategy = strategy
        self._language = language
        self._block = block_on_detection
        self._min_severity = min_severity
        self._denylist = entity_denylist
        self._allowlist = entity_allowlist or set()
        self._presidio = None

        if strategy in ("presidio", "both"):
            try:
                from presidio_analyzer import AnalyzerEngine

                self._presidio = AnalyzerEngine()
                logger.info(
                    "PIIValidator: Presidio engine initialized (lang=%s)", language
                )
            except ImportError:
                logger.warning(
                    "presidio-analyzer not installed — falling back to pattern-only. "
                    "Install with: pip install 'contextshield[presidio]'"
                )
                self._strategy = "pattern"

    def check(self, text: str) -> ValidatorResult:
        """Check text for PII.

        Args:
            text: User input to scan.

        Returns:
            ValidatorResult with detection details.
        """
        if not text:
            return ValidatorResult(validator=self.name, passed=True)

        detections: list[dict] = []

        # Strategy 1: Pattern-based
        if self._strategy in ("pattern", "both"):
            detections.extend(self._check_patterns(text))

        # Strategy 2: Presidio
        if self._strategy in ("presidio", "both") and self._presidio:
            detections.extend(self._check_presidio(text))

        # Filter by severity and allow/deny lists
        filtered = []
        for d in detections:
            entity = d["entity"]
            severity = d["severity"]

            if entity in self._allowlist:
                continue
            if self._denylist and entity not in self._denylist:
                continue
            if severity.value < self._min_severity.value:
                continue
            filtered.append(d)

        if not filtered:
            return ValidatorResult(validator=self.name, passed=True)

        max_severity = max(filtered, key=lambda d: d["severity"].value)["severity"]
        entities = list({d["entity"] for d in filtered})

        return ValidatorResult(
            validator=self.name,
            passed=not self._block,
            severity=max_severity,
            reason=f"PII detected: {', '.join(entities)}",
            score=0.9,
        )

    def _check_patterns(self, text: str) -> list[dict]:
        """Fast regex-based PII detection."""
        results = []
        for pattern, entity_name, severity in _COMPILED_PII:
            matches = pattern.findall(text)
            if matches:
                results.append(
                    {
                        "entity": entity_name,
                        "severity": severity,
                        "count": len(matches),
                        "strategy": "pattern",
                    }
                )
        return results

    def _check_presidio(self, text: str) -> list[dict]:
        """ML-based PII detection via Presidio."""
        if not self._presidio:
            return []
        try:
            results = self._presidio.analyze(
                text,
                language=self._language,
                score_threshold=0.7,
            )
            return [
                {
                    "entity": r.entity_type.lower(),
                    "severity": Severity.HIGH,
                    "count": 1,
                    "strategy": "presidio",
                    "score": r.score,
                }
                for r in results
            ]
        except Exception as e:
            logger.warning("Presidio analysis failed: %s", e)
            return []


__all__ = ["PIIValidator"]
