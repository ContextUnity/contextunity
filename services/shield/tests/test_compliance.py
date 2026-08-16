"""Tests for compliance checker."""

from __future__ import annotations

import pytest
from contextunity.shield.compliance import (
    ComplianceChecker,
    ComplianceFinding,
    ComplianceReport,
    ComplianceStandard,
    FindingSeverity,
)


def _finding(check_id: str, severity: FindingSeverity) -> ComplianceFinding:
    return ComplianceFinding(
        check_id=check_id,
        standard=ComplianceStandard.SOC2,
        description="test finding",
        severity=severity,
    )


class TestComplianceReport:
    """ComplianceReport data structure."""

    def test_empty_report_passes(self) -> None:
        report = ComplianceReport()
        assert report.passed
        assert report.critical_count == 0

    def test_noncritical_findings_pass(self) -> None:
        report = ComplianceReport(findings=[_finding("warning", FindingSeverity.WARNING)])
        assert report.passed

    def test_critical_finding_fails(self) -> None:
        report = ComplianceReport(findings=[_finding("critical", FindingSeverity.CRITICAL)])
        assert not report.passed

    def test_finding_counts(self) -> None:
        report = ComplianceReport(
            findings=[
                _finding("critical", FindingSeverity.CRITICAL),
                _finding("warning-1", FindingSeverity.WARNING),
                _finding("warning-2", FindingSeverity.WARNING),
                _finding("pass", FindingSeverity.PASS),
            ]
        )
        assert report.critical_count == 1
        assert report.warning_count == 2


class TestComplianceChecker:
    """ComplianceChecker runs checks."""

    @pytest.mark.parametrize(
        ("standards", "expected"),
        [
            (
                ["soc2"],
                [
                    ("SOC2-ENC", FindingSeverity.WARNING),
                    ("SOC2-SIGN", FindingSeverity.CRITICAL),
                    ("SOC2-AUDIT", FindingSeverity.WARNING),
                    ("SOC2-KEYMGMT", FindingSeverity.CRITICAL),
                    ("SOC2-POLICY", FindingSeverity.PASS),
                ],
            ),
            (
                ["hipaa"],
                [
                    ("HIPAA-ENC", FindingSeverity.WARNING),
                    ("HIPAA-POLICY", FindingSeverity.PASS),
                    ("HIPAA-AUDIT", FindingSeverity.WARNING),
                    ("HIPAA-TLS", FindingSeverity.WARNING),
                    ("HIPAA-5", FindingSeverity.PASS),
                ],
            ),
            (
                ["soc2", "hipaa"],
                [
                    ("SOC2-ENC", FindingSeverity.WARNING),
                    ("SOC2-SIGN", FindingSeverity.CRITICAL),
                    ("SOC2-AUDIT", FindingSeverity.WARNING),
                    ("SOC2-KEYMGMT", FindingSeverity.CRITICAL),
                    ("SOC2-POLICY", FindingSeverity.PASS),
                    ("HIPAA-ENC", FindingSeverity.WARNING),
                    ("HIPAA-POLICY", FindingSeverity.PASS),
                    ("HIPAA-AUDIT", FindingSeverity.WARNING),
                    ("HIPAA-TLS", FindingSeverity.WARNING),
                    ("HIPAA-5", FindingSeverity.PASS),
                ],
            ),
        ],
        ids=("soc2", "hipaa", "mixed"),
    )
    def test_composed_required_findings(
        self,
        monkeypatch: pytest.MonkeyPatch,
        standards: list[str],
        expected: list[tuple[str, FindingSeverity]],
    ) -> None:
        from contextunity.core.config import reset_core_config

        for name in (
            "SHIELD_ENCRYPTION_KEY",
            "CU_PROJECT_SECRET",
            "SHIELD_AUDIT_LOG_PATH",
            "GRPC_TLS_ENABLED",
        ):
            monkeypatch.delenv(name, raising=False)
        reset_core_config()
        try:
            report = ComplianceChecker(standards=standards).check()
            assert [(finding.check_id, finding.severity) for finding in report.findings] == expected
            if standards == ["soc2", "hipaa"]:
                assert report.overall_score == 0.3
        finally:
            reset_core_config()

    def test_gdpr_check(self) -> None:
        checker = ComplianceChecker(standards=["gdpr"])
        report = checker.check()
        assert report.standards == [ComplianceStandard.GDPR.value]
        assert any(
            (finding.check_id, finding.standard, finding.severity)
            == ("GDPR-1", ComplianceStandard.GDPR, FindingSeverity.PASS)
            for finding in report.findings
        )

<<<<<<< HEAD
=======
    def test_hipaa_check(self) -> None:
        checker = ComplianceChecker(standards=["hipaa"])
        report = checker.check()
        assert len(report.findings) > 0

>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
    def test_pci_dss_check(self) -> None:
        checker = ComplianceChecker(standards=["pci_dss"])
        report = checker.check()
        assert report.standards == [ComplianceStandard.PCI_DSS.value]
        assert any(
            (finding.check_id, finding.standard, finding.severity)
            == ("PCI-4", ComplianceStandard.PCI_DSS, FindingSeverity.PASS)
            for finding in report.findings
        )
<<<<<<< HEAD
=======

    def test_score_calculation(self) -> None:
        checker = ComplianceChecker(standards=["gdpr"])
        report = checker.check()
        assert 0.0 <= report.overall_score <= 1.0
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)

    def test_encryption_key_configured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from contextunity.core.config import reset_core_config

        monkeypatch.setenv("SHIELD_ENCRYPTION_KEY", "test-key")
        reset_core_config()
        try:
            checker = ComplianceChecker(standards=["gdpr"])
            report = checker.check()
            enc_finding = next(
                (f for f in report.findings if "ENC" in f.check_id),
                None,
            )
            assert enc_finding is not None
            assert enc_finding.severity == FindingSeverity.PASS
        finally:
            reset_core_config()

    def test_signing_enabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from contextunity.core.config import reset_core_config

        monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret")
        reset_core_config()
        try:
            checker = ComplianceChecker(standards=["soc2"])
            report = checker.check()
            sign_finding = next(
                (f for f in report.findings if "SIGN" in f.check_id),
                None,
            )
            assert sign_finding is not None
            assert sign_finding.severity == FindingSeverity.PASS
        finally:
            reset_core_config()

    def test_tls_disabled_is_not_reported_as_pass(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from contextunity.core.config import reset_core_config

        monkeypatch.delenv("GRPC_TLS_ENABLED", raising=False)
        reset_core_config()
        try:
            report = ComplianceChecker(standards=["hipaa"]).check()
            finding = next(finding for finding in report.findings if finding.check_id == "HIPAA-TLS")
            assert finding.severity == FindingSeverity.WARNING
            assert finding.remediation
        finally:
            reset_core_config()
