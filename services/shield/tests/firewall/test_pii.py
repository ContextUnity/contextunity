"""Tests for PIIValidator — PII detection in prompts."""

from __future__ import annotations

from typing import Literal

import pytest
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
            ("Card number 4111111111111111", Severity.CRITICAL),
            ("My SSN is 123-45-6789", Severity.CRITICAL),
            ("Born on 15.03.1990", None),
        ],
        ids=["phone", "email", "credit-card", "ssn", "date-of-birth"],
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
    """Presidio analysis failures must block rather than allow uninspected text."""

    @pytest.mark.parametrize("strategy", ["presidio", "both"])
    def test_invalid_analyzer_initialization_fails_closed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        strategy: Literal["presidio", "both"],
    ) -> None:
        monkeypatch.setattr(pii, "import_module", _load_invalid_analyzer_module)

        result = PIIValidator(strategy=strategy).check("uninspected prompt")

        assert result.validator == "pii"
        assert not result.passed
        assert result.severity == Severity.CRITICAL
        assert "unavailable" in result.reason

    def test_analyzer_failure_fails_closed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(pii, "import_module", _load_failing_analyzer_module)

        validator = PIIValidator(strategy="presidio")

        result = validator.check("uninspected prompt")

        assert result.validator == "pii"
        assert not result.passed
        assert result.severity == Severity.CRITICAL
        assert "unavailable" in result.reason
