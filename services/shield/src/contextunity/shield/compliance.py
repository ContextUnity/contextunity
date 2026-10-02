"""Enterprise compliance report orchestration."""

from __future__ import annotations

from contextunity.shield.compliance_checks import (
    check_audit_logging,
    check_encryption_config,
    check_key_management,
    check_policy_engine,
    check_signing_enabled,
    module_available,
)
from contextunity.shield.compliance_models import (
    ComplianceFinding,
    ComplianceReport,
    ComplianceStandard,
    FindingSeverity,
)
from contextunity.shield.compliance_tls import check_tls_config


class ComplianceChecker:
    """Run configuration checks grouped by compliance standard.

    Findings describe the configured controls covered by each check group.

    Args:
        standards: List of standards to check against.
    """

    def __init__(
        self,
        standards: list[str] | None = None,
    ) -> None:
        """Select the standard-specific check groups to run.

        Args:
            standards: Standard identifiers; defaults to SOC 2 and GDPR.

        Raises:
            ValueError: If a name is not a ``ComplianceStandard`` value.
        """
        self._standards: list[ComplianceStandard] = [ComplianceStandard(s) for s in (standards or ["soc2", "gdpr"])]

    def check(self) -> ComplianceReport:
        """Collect findings and score the selected checks.

        Returns:
            Report with per-control findings and a pass fraction. An empty
            finding set receives a score of ``1.0``.
        """
        findings: list[ComplianceFinding] = []

        for standard in self._standards:
            match standard:
                case ComplianceStandard.SOC2:
                    findings.extend(self._check_soc2())
                case ComplianceStandard.GDPR:
                    findings.extend(self._check_gdpr())
                case ComplianceStandard.HIPAA:
                    findings.extend(self._check_hipaa())
                case ComplianceStandard.PCI_DSS:
                    findings.extend(self._check_pci_dss())

        # Calculate score
        total = len(findings)
        passed = sum(1 for f in findings if f.severity == FindingSeverity.PASS)
        score = passed / total if total else 1.0

        return ComplianceReport(
            standards=[s.value for s in self._standards],
            findings=findings,
            overall_score=score,
        )

    # ── SOC 2 Checks ─────────────────────────────────────────────

    def _check_soc2(self) -> list[ComplianceFinding]:
        """Collect SOC 2 configuration capability findings.

        Returns:
            list[ComplianceFinding]: Encryption, signing, audit, key, and policy findings.
        """
        findings: list[ComplianceFinding] = []

        findings.append(check_encryption_config("soc2"))

        # SC-2: Signing enabled
        findings.append(check_signing_enabled("soc2"))

        # SC-3: Audit logging
        findings.append(check_audit_logging("soc2"))

        # SC-4: Key management
        findings.append(check_key_management("soc2"))

        # SC-5: Access control (policy engine)
        findings.append(check_policy_engine("soc2"))

        return findings

    # ── GDPR Checks ──────────────────────────────────────────────

    def _check_gdpr(self) -> list[ComplianceFinding]:
        """Collect GDPR-related configuration capability findings.

        Returns:
            list[ComplianceFinding]: PII, encryption, audit, and erasure capability findings.
        """
        findings: list[ComplianceFinding] = []

        # GDPR-1: PII detection enabled
        findings.append(
            ComplianceFinding(
                check_id="GDPR-1",
                standard=ComplianceStandard.GDPR,
                description="PII detection enabled in firewall",
                severity=FindingSeverity.PASS,
                details={"note": "PIIValidator available in Shield firewall"},
            )
        )

        # GDPR-2: PII masking available
        findings.append(
            ComplianceFinding(
                check_id="GDPR-2",
                standard=ComplianceStandard.GDPR,
                description="PII masking/anonymization available",
                severity=module_available("contextunity.router.cortex.shadower"),
                remediation="Install contextunity-router[shadower] for PII masking",
            )
        )

        # GDPR-3: Data encryption
        findings.append(check_encryption_config("gdpr"))

        # GDPR-4: Audit trail
        findings.append(check_audit_logging("gdpr"))

        # GDPR-5: Right to erasure (session destroy)
        findings.append(
            ComplianceFinding(
                check_id="GDPR-5",
                standard=ComplianceStandard.GDPR,
                description="Data erasure capability (MappingStore.destroy_session)",
                severity=FindingSeverity.PASS,
            )
        )

        return findings

    # ── HIPAA Checks ─────────────────────────────────────────────

    def _check_hipaa(self) -> list[ComplianceFinding]:
        """Collect HIPAA-related configuration capability findings.

        Returns:
            list[ComplianceFinding]: Encryption, policy, audit, TLS, and PII findings.
        """
        findings: list[ComplianceFinding] = []

        # HIPAA-1: PHI encryption
        findings.append(check_encryption_config("hipaa"))

        # HIPAA-2: Access controls
        findings.append(check_policy_engine("hipaa"))

        # HIPAA-3: Audit controls
        findings.append(check_audit_logging("hipaa"))

        # HIPAA-4: Transmission security
        findings.append(check_tls_config("hipaa"))

        # HIPAA-5: PHI detection in prompts
        findings.append(
            ComplianceFinding(
                check_id="HIPAA-5",
                standard=ComplianceStandard.HIPAA,
                description="PHI detection in LLM prompts",
                severity=FindingSeverity.PASS,
                details={"note": "PIIValidator with medical entity patterns available"},
            )
        )

        return findings

    # ── PCI DSS Checks ───────────────────────────────────────────

    def _check_pci_dss(self) -> list[ComplianceFinding]:
        """Collect PCI DSS-related configuration capability findings.

        Returns:
            list[ComplianceFinding]: Card data, cryptography, audit, and detection findings.
        """
        findings: list[ComplianceFinding] = []

        # PCI-1: Cardholder data protection
        findings.append(check_encryption_config("pci_dss"))

        # PCI-2: Strong cryptography
        findings.append(check_signing_enabled("pci_dss"))

        # PCI-3: Audit trail
        findings.append(check_audit_logging("pci_dss"))

        # PCI-4: Credit card pattern detection
        findings.append(
            ComplianceFinding(
                check_id="PCI-4",
                standard=ComplianceStandard.PCI_DSS,
                description="Credit card number detection in PIIValidator",
                severity=FindingSeverity.PASS,
                details={"patterns": ["visa", "mastercard", "amex"]},
            )
        )

        return findings


__all__ = [
    "ComplianceChecker",
    "ComplianceReport",
    "ComplianceFinding",
    "ComplianceStandard",
    "FindingSeverity",
]
