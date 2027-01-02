"""Detect PII in prompts before LLM processing and return a block/allow decision.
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
from typing import ClassVar, Literal, Protocol, TypedDict, TypeGuard

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.parsing import yaml_load
from contextunity.shield.firewall.validators import Severity, ValidatorResult
from pydantic import BaseModel, ConfigDict, Field

logger = get_contextunit_logger(__name__)

# ── Pattern-Based PII Detection ──────────────────────────────────


class _PresidioResultLike(Protocol):
    """Represent and manage Presidio Result Like logic within the system."""

    entity_type: str
    score: float


class _PresidioAnalyzerLike(Protocol):
    """Represent and manage Presidio Analyzer Like logic within the system."""

    def analyze(self, text: str, *, language: str, score_threshold: float) -> list[_PresidioResultLike]:
        """Return recognized PII entities above the score threshold.

        Args:
            text: Input to inspect for PII.
            language: Language code passed to the analyzer.
            score_threshold: Minimum entity confidence to include.

        Returns:
            Recognized entity types with their confidence scores.
        """
        ...


def _is_presidio_analyzer(value: object) -> TypeGuard[_PresidioAnalyzerLike]:
    analyze = getattr(value, "analyze", None)
    return callable(analyze)


class _PIIDetection(TypedDict):
    entity: str
    severity: Severity
    count: int
    strategy: str


class _PIIRule(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    pattern: str = Field(min_length=1)
    severity: str = "MEDIUM"


class _PIIRuleFile(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, extra="forbid")

    rules: list[_PIIRule] = Field(min_length=1)


def load_pii_rules(yaml_path: str | Path | None = None) -> list[tuple[re.Pattern[str], str, Severity]]:
    """Compile configured PII regexes from a YAML rules file.

    Args:
        yaml_path: Optional rules file; defaults to the bundled ``rules/pii.yaml``.

    Returns:
        Compiled ``(pattern, name, severity)`` entries for every configured rule.

    Raises:
        ConfigurationError: If the file is unreadable or any rule is invalid.
    """
    path = Path(yaml_path) if yaml_path else Path(__file__).parent / "rules" / "pii.yaml"
    try:
        with path.open(encoding="utf-8") as stream:
            rules = _PIIRuleFile.model_validate(yaml_load(stream)).rules
        return [(re.compile(rule.pattern), rule.name, Severity[rule.severity.upper()]) for rule in rules]
    except Exception as exc:
        raise ConfigurationError(f"Invalid PII rules file {path}: {exc}") from exc


_COMPILED_PII = load_pii_rules()

# _PII_PATTERNS list is now dynamically loaded from rules/pii.yaml


class PIIValidator:
    """Detect PII in user input and optionally block it.

    Blocking depends on ``block_on_detection`` and severity filters.
    For PII masking (replacement), use contextunity.router.cortex.shadower.

    Args:
        strategy: Detection strategy: ``pattern``, ``presidio``, or ``both``.
        language: Language for Presidio analysis.
        block_on_detection: If True, detection means block (passed=False).
        min_severity: Minimum severity to trigger detection.
        entity_denylist: PII types to block (None = block all).
        entity_allowlist: PII types to allow (overrides denylist).
        rules_path: Optional path to a custom YAML rules file.
    """

    name: ClassVar[str] = "pii"
    _strategy: Literal["pattern", "presidio", "both"]
    _language: str
    _block: bool
    _min_severity: Severity
    _denylist: set[str] | None
    _allowlist: set[str]
    _presidio: _PresidioAnalyzerLike | None
    _compiled_pii: list[tuple[re.Pattern[str], str, Severity]]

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
        """Configure regex and optional Presidio PII checks.

        Args:
            strategy: ``pattern``, ``presidio``, or ``both``.
            language: Language passed to Presidio analysis.
            block_on_detection: Whether qualifying PII produces a block.
            min_severity: Lowest severity that counts as a detection.
            entity_denylist: Optional set of PII entity types to consider.
            entity_allowlist: Entity types excluded from blocking.
            rules_path: Optional custom YAML rules file.

        Raises:
            ConfigurationError: If the rules file is invalid, or the strategy
                needs Presidio and its analyzer cannot be initialized.
        """
        self._strategy = strategy
        self._language = language
        self._block = block_on_detection
        self._min_severity = min_severity
        self._denylist = entity_denylist
        self._allowlist = entity_allowlist or set()
        self._presidio = None
        self._compiled_pii = load_pii_rules(rules_path) if rules_path else _COMPILED_PII

        if strategy in ("presidio", "both"):
            try:
                analyzer: object = import_module("presidio_analyzer").AnalyzerEngine()
            except Exception as exc:
                raise ConfigurationError(
                    f"PII strategy '{strategy}' requires a working presidio-analyzer. "
                    + "Install with: pip install 'contextunity.shield[presidio]'"
                ) from exc
            if not _is_presidio_analyzer(analyzer):
                raise ConfigurationError("Presidio AnalyzerEngine returned an invalid analyzer")
            self._presidio = analyzer
            logger.info("PIIValidator: Presidio engine initialized (lang=%s)", language)

    def check(self, text: str) -> ValidatorResult:
        """Check text for PII.

        Args:
            text: User input to scan.

        Returns:
            ValidatorResult with detection details.
        """
        if not text:
            return ValidatorResult(validator=self.name, passed=True)

        detections: list[_PIIDetection] = []

        # Strategy 1: Pattern-based
        if self._strategy in ("pattern", "both"):
            detections.extend(self._check_patterns(text))

        # Strategy 2: Presidio
        if self._presidio is not None:
            try:
                detections.extend(self._check_presidio(self._presidio, text))
            except Exception:
                logger.warning("Presidio analysis failed; blocking uninspected prompt")
                return ValidatorResult(
                    validator=self.name,
                    passed=False,
                    severity=Severity.CRITICAL,
                    reason="PII analyzer unavailable",
                    score=1.0,
                )

        # Filter by severity and allow/deny lists
        filtered: list[_PIIDetection] = []
        for detection in detections:
            entity = detection["entity"]
            severity = detection["severity"]

            if entity in self._allowlist:
                continue
            if self._denylist and entity not in self._denylist:
                continue
            if severity.value < self._min_severity.value:
                continue
            filtered.append(detection)

        if not filtered:
            return ValidatorResult(validator=self.name, passed=True)

        def _severity_value(detection: _PIIDetection) -> int:
            return detection["severity"].value

        max_severity = max(filtered, key=_severity_value)["severity"]
        entities = list({detection["entity"] for detection in filtered})

        return ValidatorResult(
            validator=self.name,
            passed=not self._block,
            severity=max_severity,
            reason=f"PII detected: {', '.join(entities)}",
            score=0.9,
        )

    def _check_patterns(self, text: str) -> list[_PIIDetection]:
        """Fast regex-based PII detection.

        Args:
            text: Input scanned with compiled regex rules.

        Returns:
            One finding per matching pattern, including match count.
        """
        results: list[_PIIDetection] = []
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

    def _check_presidio(self, analyzer: _PresidioAnalyzerLike, text: str) -> list[_PIIDetection]:
        """ML-based PII detection via Presidio.

        Args:
            analyzer: Presidio engine verified at initialization.
            text: Input passed to the Presidio analyzer.

        Returns:
            Presidio findings.
        """
        results = analyzer.analyze(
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
            }
            for r in results
        ]


__all__ = ["PIIValidator"]
