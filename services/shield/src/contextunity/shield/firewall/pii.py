"""PII detection validator — detect PII in prompts before LLM processing.
Unlike contextunity.router's cortex/privacy (which masks/replaces PII), this validator
DETECTS PII and produces a block/allow decision. It answers the question:
"Should this request be allowed to proceed?"
Two strategies:
1. Pattern-based: fast regex matching (~0.1ms)
2. Presidio-based: ML entity recognition (requires presidio, ~5ms)
Integration with Router privacy:
    Shield DETECTS → Router MASKS → LLM processes → Router UNMASKS
Usage:
    from contextunity.shield.firewall.pii import PIIValidator
    validator = PIIValidator(strategy="pattern")
    result = validator.check("My SSN is 123-45-6789")
"""

from __future__ import annotations

import re
from importlib import import_module
from pathlib import Path
from typing import Literal, Protocol, cast

from contextunity.core import get_contextunit_logger
from contextunity.shield.firewall.validators import Severity, ValidatorResult

logger = get_contextunit_logger(__name__)

# ── Pattern-Based PII Detection ──────────────────────────────────


class _PresidioResultLike(Protocol):
    """Represent and manage Presidio Result Like logic within the system."""

    entity_type: str
    score: float


class _PresidioAnalyzerLike(Protocol):
    """Represent and manage Presidio Analyzer Like logic within the system."""

    def analyze(self, text: str, *, language: str, score_threshold: float) -> list[_PresidioResultLike]:
        """Analyze.

        Args:
            text (str): The text parameter.

        Returns:
            list[_PresidioResultLike]: A list of list[_PresidioResultLike].
        """
        ...


def load_pii_rules(yaml_path: str | Path | None = None) -> list[tuple[re.Pattern[str], str, Severity]]:
    """Load PII patterns from a YAML file.

    Args:
        yaml_path (str | Path | None): The yaml path parameter.

    Returns:
        list[tuple[re.Pattern[str], str, Severity]]: A list of list[tuple[re.Pattern[str], str, Severity]].
    """
    if not yaml_path:
        yaml_path = Path(__file__).parent / "rules" / "pii.yaml"

    compiled_rules: list[tuple[re.Pattern[str], str, Severity]] = []

    try:
        import yaml

        with open(yaml_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        for rule in data.get("rules", []):
            pattern = rule.get("pattern")
            name = rule.get("name")
            severity_str = rule.get("severity", "MEDIUM")

            if not pattern or not name:
                continue

            severity = getattr(Severity, severity_str.upper(), Severity.MEDIUM)
            compiled_rules.append((re.compile(pattern, re.UNICODE), name, severity))
    except Exception as e:
        logger.warning("Failed to load PII rules from %s: %s", yaml_path, e)

    return compiled_rules


_COMPILED_PII = load_pii_rules()

# _PII_PATTERNS list is now dynamically loaded from rules/pii.yaml


class PIIValidator:
    """Detect PII in user input.

    This is a firewall validator that blocks requests containing PII.
    For PII masking (replacement), use contextunity.router.cortex.privacy.

    Args:
        strategy: Detection strategy — "pattern" (fast) or "presidio" (ML).
        language: Language for Presidio analysis.
        block_on_detection: If True, detection means block (passed=False).
        min_severity: Minimum severity to trigger detection.
        entity_denylist: PII types to block (None = block all).
        entity_allowlist: PII types to allow (overrides denylist).
        rules_path: Optional path to a custom YAML rules file.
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
        rules_path: str | Path | None = None,
    ) -> None:
        """Initialize a new instance of PIIValidator."""
        self._strategy = strategy
        self._language = language
        self._block = block_on_detection
        self._min_severity = min_severity
        self._denylist = entity_denylist
        self._allowlist = entity_allowlist or set()
        self._presidio: _PresidioAnalyzerLike | None = None
        self._compiled_pii = load_pii_rules(rules_path) if rules_path else _COMPILED_PII

        if strategy in ("presidio", "both"):
            try:
                presidio_module = import_module("presidio_analyzer")
                analyzer_engine = getattr(presidio_module, "AnalyzerEngine")
                self._presidio = analyzer_engine()
                logger.info("PIIValidator: Presidio engine initialized (lang=%s)", language)
            except ImportError:
                logger.warning(
                    "presidio-analyzer not installed — falling back to pattern-only. "
                    "Install with: pip install 'contextunity.shield[presidio]'"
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

        detections: list[dict[str, object]] = []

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
            severity = cast(Severity, d["severity"])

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

    def _check_patterns(self, text: str) -> list[dict[str, object]]:
        """Fast regex-based PII detection.

        Args:
            text (str): The text parameter.

        Returns:
            list[dict[str, object]]: A list of list[dict[str, object]].
        """
        results = []
        for pattern, entity_name, severity in self._compiled_pii:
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

    def _check_presidio(self, text: str) -> list[dict[str, object]]:
        """ML-based PII detection via Presidio.

        Args:
            text (str): The text parameter.

        Returns:
            list[dict[str, object]]: A list of list[dict[str, object]].
        """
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
