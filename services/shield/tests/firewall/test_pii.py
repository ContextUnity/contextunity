"""Tests for PIIValidator — PII detection in prompts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.firewall import pii
from contextunity.shield.firewall.pii import PIIValidator
from contextunity.shield.firewall.validators import Severity


class _FailingAnalyzer:
    """Presidio-shaped analyzer that models an unavailable analysis backend."""

    def analyze(self, text: str, *, language: str, score_threshold: float) -> list[object]:
        raise RuntimeError("analyzer backend unavailable")


class _FailingAnalyzerModule:
    """Presidio module stand-in whose constructor returns a failing analyzer."""

    @staticmethod
    def AnalyzerEngine() -> object:
        return _FailingAnalyzer()


class _InvalidAnalyzerModule:
    """Presidio module stand-in whose constructor returns an invalid object."""

    @staticmethod
    def AnalyzerEngine() -> object:
        return object()


def _load_invalid_analyzer_module(_: str) -> _InvalidAnalyzerModule:
    return _InvalidAnalyzerModule()


def _load_failing_analyzer_module(_: str) -> _FailingAnalyzerModule:
    return _FailingAnalyzerModule()


def _load_missing_module(name: str) -> object:
    raise ImportError(name)


class _BrokenEngineModule:
    """Presidio module stand-in whose constructor cannot load its models."""

    @staticmethod
    def AnalyzerEngine() -> object:
        raise OSError("model files missing")


def _load_broken_engine_module(_: str) -> _BrokenEngineModule:
    return _BrokenEngineModule()


class TestRuleLoading:
    """PII rule files load completely or not at all."""

    @pytest.mark.parametrize(
        "content",
        [
            None,
            "rules: [",
            "- rules",
            "other: []",
            "rules: text",
            "rules: []",
            "rules: [{name: a}]",
            "rules: [{pattern: a}]",
            "rules: [{name: a, pattern: a, severity: SEVERE}]",
            "rules: [{name: a, pattern: a}, {name: b, pattern: '('}]",
        ],
    )
    def test_invalid_rules_are_rejected(self, tmp_path: Path, content: str | None) -> None:
        path = tmp_path / "pii.yaml"
        if content is not None:
            path.write_text(content, encoding="utf-8")
        with pytest.raises(ConfigurationError, match="Invalid PII rules file"):
            PIIValidator(rules_path=path)

    def test_custom_rules_apply(self, tmp_path: Path) -> None:
        path = tmp_path / "pii.yaml"
        path.write_text("rules: [{name: badge, pattern: 'B-[0-9]+', severity: high}]", encoding="utf-8")
        assert PIIValidator(rules_path=path).check("badge B-42").severity is Severity.HIGH


class TestPatternDetection:
    """Pattern-based PII detection."""

    @pytest.fixture
    def validator(self) -> PIIValidator:
        return PIIValidator(strategy="pattern")

    @pytest.mark.parametrize(
        ("text", "severity"),
        [
            ("Зателефонуйте мені +380501234567", None),
            ("Пишіть на john@example.com", None),
            ("mail .first.last@example.com", None),
            ("IBAN DE89ABCD1234567890123", Severity.HIGH),
            ("Card number 4111111111111111", Severity.CRITICAL),
            ("My SSN is 123-45-6789", Severity.CRITICAL),
            ("Born on 15.03.1990", None),
        ],
        ids=["phone", "email", "dotted-email", "iban", "credit-card", "ssn", "date-of-birth"],
    )
    def test_detects_pattern(
        self,
        validator: PIIValidator,
        text: str,
        severity: Severity | None,
    ) -> None:
        result = validator.check(text)
        assert not result.passed
        if severity is not None:
            assert result.severity == severity

    @pytest.mark.parametrize("text", ["Загальне питання про медицину", ""], ids=["clean", "empty"])
    def test_non_pii_inputs_pass(self, validator: PIIValidator, text: str) -> None:
        assert validator.check(text).passed


class TestEntityAllowlist:
    """Entity allow/deny list filtering."""

    def test_allowlist_skips_entity(self) -> None:
        validator = PIIValidator(
            strategy="pattern",
            entity_allowlist={"email"},
        )
        result = validator.check("Contact me at john@example.com")
        assert result.passed  # email is allowed

    def test_denylist_only_blocks_listed(self) -> None:
        validator = PIIValidator(
            strategy="pattern",
            entity_denylist={"credit_card"},
        )
        # Phone is NOT in denylist
        result = validator.check("+380501234567")
        assert result.passed

        # Credit card IS in denylist
        result = validator.check("4111111111111111")
        assert not result.passed


class TestSeverityFiltering:
    """Minimum severity filtering."""

    def test_min_severity_skips_low(self) -> None:
        validator = PIIValidator(
            strategy="pattern",
            min_severity=Severity.HIGH,
        )
        # IP address is LOW severity
        result = validator.check("Server at 192.168.1.1")
        assert result.passed

    def test_min_severity_catches_high(self) -> None:
        validator = PIIValidator(
            strategy="pattern",
            min_severity=Severity.HIGH,
        )
        result = validator.check("4111111111111111")
        assert not result.passed


class TestPresidioFailureHandling:
    """Presidio analysis failures block uninspected text."""

    @pytest.mark.parametrize("strategy", ["presidio", "both"])
    @pytest.mark.parametrize("load", [_load_invalid_analyzer_module, _load_missing_module, _load_broken_engine_module])
    def test_invalid_analyzer_initialization_fails_closed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        strategy: Literal["presidio", "both"],
        load: Callable[[str], object],
    ) -> None:
        monkeypatch.setattr(pii, "import_module", load)

        with pytest.raises(ConfigurationError) as caught:
            PIIValidator(strategy=strategy)

        assert caught.value.code == "CONFIGURATION_ERROR"
        assert "presidio" in caught.value.message.lower()

        # Pattern detection does not depend on the analyzer.
        result = PIIValidator(strategy="pattern").check("My SSN is 123-45-6789")
        assert not result.passed
        assert result.severity == Severity.CRITICAL

    def test_analyzer_failure_fails_closed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(pii, "import_module", _load_failing_analyzer_module)

        validator = PIIValidator(strategy="presidio")

        result = validator.check("uninspected prompt")

        assert result.validator == "pii"
        assert not result.passed
        assert result.severity == Severity.CRITICAL
        assert "unavailable" in result.reason
