"""Tests for PIIValidator — PII detection in prompts."""

import pytest
from contextunity.shield.firewall.pii import PIIValidator
from contextunity.shield.firewall.validators import Severity


class TestPatternDetection:
    """Pattern-based PII detection."""

    @pytest.fixture
    def validator(self):
        return PIIValidator(strategy="pattern")

    def test_detect_phone_number(self, validator):
        result = validator.check("Зателефонуйте мені +380501234567")
        assert not result.passed
        assert "phone" in result.reason

    def test_detect_email(self, validator):
        result = validator.check("Пишіть на john@example.com")
        assert not result.passed
        assert "email" in result.reason

    def test_detect_credit_card(self, validator):
        result = validator.check("Card number 4111111111111111")
        assert not result.passed
        assert "credit_card" in result.reason
        assert result.severity == Severity.CRITICAL

    def test_detect_ssn(self, validator):
        result = validator.check("My SSN is 123-45-6789")
        assert not result.passed
        assert "ssn" in result.reason
        assert result.severity == Severity.CRITICAL

    def test_detect_dob(self, validator):
        result = validator.check("Born on 15.03.1990")
        assert not result.passed
        assert "date_of_birth" in result.reason

    def test_clean_text_passes(self, validator):
        result = validator.check("Загальне питання про медицину")
        assert result.passed

    def test_empty_text_passes(self, validator):
        result = validator.check("")
        assert result.passed


class TestEntityAllowlist:
    """Entity allow/deny list filtering."""

    def test_allowlist_skips_entity(self):
        validator = PIIValidator(
            strategy="pattern",
            entity_allowlist={"email"},
        )
        result = validator.check("Contact me at john@example.com")
        assert result.passed  # email is allowed

    def test_denylist_only_blocks_listed(self):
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

    def test_min_severity_skips_low(self):
        validator = PIIValidator(
            strategy="pattern",
            min_severity=Severity.HIGH,
        )
        # IP address is LOW severity
        result = validator.check("Server at 192.168.1.1")
        assert result.passed

    def test_min_severity_catches_high(self):
        validator = PIIValidator(
            strategy="pattern",
            min_severity=Severity.HIGH,
        )
        result = validator.check("4111111111111111")
        assert not result.passed
