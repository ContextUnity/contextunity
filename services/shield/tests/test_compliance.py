"""Tests for compliance checker."""

from contextunity.shield.compliance import (
    ComplianceChecker,
    ComplianceReport,
    ComplianceStandard,
    FindingSeverity,
)


class TestComplianceReport:
    """ComplianceReport data structure."""

    def test_empty_report_passes(self):
        report = ComplianceReport()
        assert report.passed
        assert report.critical_count == 0

    def test_summary(self):
        report = ComplianceReport(
            standards=["soc2"],
            overall_score=0.8,
        )
        summary = report.summary()
        assert "PASSED" in summary
        assert "soc2" in summary


class TestComplianceChecker:
    """ComplianceChecker runs checks."""

    def test_soc2_check(self):
        checker = ComplianceChecker(standards=["soc2"])
        report = checker.check()
        assert len(report.findings) > 0
        assert all(f.standard == ComplianceStandard.SOC2 for f in report.findings)

    def test_gdpr_check(self):
        checker = ComplianceChecker(standards=["gdpr"])
        report = checker.check()
        assert len(report.findings) > 0
        assert any("PII" in f.description or "masking" in f.description.lower() for f in report.findings)

    def test_hipaa_check(self):
        checker = ComplianceChecker(standards=["hipaa"])
        report = checker.check()
        assert len(report.findings) > 0

    def test_pci_dss_check(self):
        checker = ComplianceChecker(standards=["pci_dss"])
        report = checker.check()
        assert any("credit card" in f.description.lower() for f in report.findings)

    def test_all_standards(self):
        checker = ComplianceChecker(standards=["soc2", "gdpr", "hipaa", "pci_dss"])
        report = checker.check()
        standards_found = {f.standard for f in report.findings}
        assert ComplianceStandard.SOC2 in standards_found
        assert ComplianceStandard.GDPR in standards_found
        assert ComplianceStandard.HIPAA in standards_found
        assert ComplianceStandard.PCI_DSS in standards_found

    def test_score_calculation(self):
        checker = ComplianceChecker(standards=["gdpr"])
        report = checker.check()
        assert 0.0 <= report.overall_score <= 1.0

    def test_encryption_key_configured(self, monkeypatch):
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

    def test_signing_enabled(self, monkeypatch):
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
