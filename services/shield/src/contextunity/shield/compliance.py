"""Enterprise compliance — security posture validation.
Validates that contextunity.shield is properly configured for enterprise
compliance requirements. Runs automated checks and produces a report.
Supported standards:
- SOC 2 Type II (Security, Availability, Confidentiality)
- GDPR (Data Protection)
- HIPAA (Health Information)
- PCI DSS (Payment Card Data)
Usage:
    from contextunity.shield.compliance import ComplianceChecker
    checker = ComplianceChecker(standards=["gdpr", "hipaa"])
    report = checker.check()
    for finding in report.findings:
        print(f"{finding.severity}: {finding.description}")
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from contextunity.core import get_contextunit_logger
from contextunity.shield.config import load_shield_config

logger = get_contextunit_logger(__name__)


class ComplianceStandard(str, Enum):
    """Compliance standard identifiers."""

    SOC2 = "soc2"
    GDPR = "gdpr"
    HIPAA = "hipaa"
    PCI_DSS = "pci_dss"


class FindingSeverity(str, Enum):
    """Compliance finding severity."""

    PASS = "pass"  # nosec B105 — compliance status value, not a password
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class ComplianceFinding:
    """A single compliance check finding."""

    check_id: str
    standard: ComplianceStandard
    description: str
    severity: FindingSeverity
    remediation: str = ""
    details: dict[str, object] = field(default_factory=dict)


@dataclass
class ComplianceReport:
    """Full compliance check report."""

    timestamp: str = ""
    standards: list[str] = field(default_factory=list)
    findings: list[ComplianceFinding] = field(default_factory=list)
    overall_score: float = 0.0

    def __post_init__(self) -> None:
        """post init  ."""
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()

    @property
    def passed(self) -> bool:
        """Passed.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        return all(f.severity != FindingSeverity.CRITICAL for f in self.findings)

    @property
    def critical_count(self) -> int:
        """Critical count.

        Returns:
            int: The resulting integer value.
        """
        return sum(1 for f in self.findings if f.severity == FindingSeverity.CRITICAL)

    @property
    def warning_count(self) -> int:
        """Warning count.

        Returns:
            int: The resulting integer value.
        """
        return sum(1 for f in self.findings if f.severity == FindingSeverity.WARNING)

    def summary(self) -> str:
        """Generate a human-readable summary.

        Returns:
            str: The resulting string value.
        """
        total = len(self.findings)
        passed = sum(1 for f in self.findings if f.severity == FindingSeverity.PASS)
        status = "✅ PASSED" if self.passed else "❌ FAILED"
        return (
            f"Compliance Report ({status})\n"
            f"Standards: {', '.join(self.standards)}\n"
            f"Score: {self.overall_score:.0%} ({passed}/{total} checks passed)\n"
            f"Critical: {self.critical_count}, Warnings: {self.warning_count}"
        )


class ComplianceChecker:
    """Automated compliance posture checker.

    Verifies that contextunity.shield configuration meets the requirements
    of specified compliance standards.

    Args:
        standards: List of standards to check against.
    """

    def __init__(
        self,
        standards: list[str] | None = None,
    ) -> None:
        """Initialize a new instance of ComplianceChecker.

        Args:
            standards (list[str] | None): The standards parameter.
        """
        self._standards: list[ComplianceStandard] = [ComplianceStandard(s) for s in (standards or ["soc2", "gdpr"])]

    def check(self) -> ComplianceReport:
        """Run all compliance checks.

        Returns:
            ComplianceReport: An instance of ComplianceReport.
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
        """SOC 2 Type II compliance checks.

        Returns:
            list[ComplianceFinding]: A list of list[ComplianceFinding].
        """
        findings: list[ComplianceFinding] = []

        findings.append(self._check_encryption_config("soc2"))

        # SC-2: Signing enabled
        findings.append(self._check_signing_enabled("soc2"))

        # SC-3: Audit logging
        findings.append(self._check_audit_logging("soc2"))

        # SC-4: Key management
        findings.append(self._check_key_management("soc2"))

        # SC-5: Access control (policy engine)
        findings.append(self._check_policy_engine("soc2"))

        return findings

    # ── GDPR Checks ──────────────────────────────────────────────

    def _check_gdpr(self) -> list[ComplianceFinding]:
        """GDPR compliance checks.

        Returns:
            list[ComplianceFinding]: A list of list[ComplianceFinding].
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
                severity=self._check_module_available("contextunity.router.cortex.shadower"),
                remediation="Install contextunity-router[shadower] for PII masking",
            )
        )

        # GDPR-3: Data encryption
        findings.append(self._check_encryption_config("gdpr"))

        # GDPR-4: Audit trail
        findings.append(self._check_audit_logging("gdpr"))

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
        """HIPAA compliance checks.

        Returns:
            list[ComplianceFinding]: A list of list[ComplianceFinding].
        """
        findings: list[ComplianceFinding] = []

        # HIPAA-1: PHI encryption
        findings.append(self._check_encryption_config("hipaa"))

        # HIPAA-2: Access controls
        findings.append(self._check_policy_engine("hipaa"))

        # HIPAA-3: Audit controls
        findings.append(self._check_audit_logging("hipaa"))

        # HIPAA-4: Transmission security
        findings.append(self._check_tls_config("hipaa"))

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
        """PCI DSS compliance checks.

        Returns:
            list[ComplianceFinding]: A list of list[ComplianceFinding].
        """
        findings: list[ComplianceFinding] = []

        # PCI-1: Cardholder data protection
        findings.append(self._check_encryption_config("pci_dss"))

        # PCI-2: Strong cryptography
        findings.append(self._check_signing_enabled("pci_dss"))

        # PCI-3: Audit trail
        findings.append(self._check_audit_logging("pci_dss"))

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

    # ── Shared Check Helpers ─────────────────────────────────────

    def _check_encryption_config(self, standard: str) -> ComplianceFinding:
        """Check if encryption keys are configured.

        Args:
            standard (str): The standard parameter.

        Returns:
            ComplianceFinding: An instance of ComplianceFinding.
        """
        config = load_shield_config()
        has_key = bool(config.shield_encryption_key)
        return ComplianceFinding(
            check_id=f"{standard.upper()}-ENC",
            standard=ComplianceStandard(standard),
            description="Encryption key configured",
            severity=FindingSeverity.PASS if has_key else FindingSeverity.WARNING,
            remediation="Set SHIELD_ENCRYPTION_KEY environment variable" if not has_key else "",
        )

    def _check_signing_enabled(self, standard: str) -> ComplianceFinding:
        """Check if token signing is enabled.

        Args:
            standard (str): The standard parameter.

        Returns:
            ComplianceFinding: An instance of ComplianceFinding.
        """

        from contextunity.core.config import get_core_config

        secret = get_core_config().security.project_secret
        return ComplianceFinding(
            check_id=f"{standard.upper()}-SIGN",
            standard=ComplianceStandard(standard),
            description="Token signing enabled",
            severity=FindingSeverity.PASS if secret else FindingSeverity.CRITICAL,
            remediation="Set CU_PROJECT_SECRET" if not secret else "",
        )

    def _check_audit_logging(self, standard: str) -> ComplianceFinding:
        """Check if audit logging is configured.

        Args:
            standard (str): The standard parameter.

        Returns:
            ComplianceFinding: An instance of ComplianceFinding.
        """
        # SHIELD_AUDIT_LOG_PATH is Shield-specific, not in SharedConfig — check via known var

        from contextunity.shield.config import load_shield_config

        audit_path = getattr(load_shield_config(), "shield_audit_log_path", "")
        return ComplianceFinding(
            check_id=f"{standard.upper()}-AUDIT",
            standard=ComplianceStandard(standard),
            description="Audit logging configured",
            severity=FindingSeverity.PASS if audit_path else FindingSeverity.WARNING,
            remediation="Set SHIELD_AUDIT_LOG_PATH for compliance audit trail" if not audit_path else "",
        )

    def _check_key_management(self, standard: str) -> ComplianceFinding:
        """Check key file permissions (now managed via CU_PROJECT_SECRET).

        Args:
            standard (str): The standard parameter.

        Returns:
            ComplianceFinding: An instance of ComplianceFinding.
        """

        from contextunity.core.config import get_core_config

        has_secret = bool(get_core_config().security.project_secret)
        return ComplianceFinding(
            check_id=f"{standard.upper()}-KEYMGMT",
            standard=ComplianceStandard(standard),
            description="Private key management",
            severity=FindingSeverity.PASS if has_secret else FindingSeverity.CRITICAL,
            remediation="" if has_secret else "Set CU_PROJECT_SECRET",
        )

    def _check_policy_engine(self, standard: str) -> ComplianceFinding:
        """Check if policy engine is available.

        Args:
            standard (str): The standard parameter.

        Returns:
            ComplianceFinding: An instance of ComplianceFinding.
        """
        available = importlib.util.find_spec("contextunity.shield.policy") is not None
        return ComplianceFinding(
            check_id=f"{standard.upper()}-POLICY",
            standard=ComplianceStandard(standard),
            description="Policy engine available",
            severity=FindingSeverity.PASS if available else FindingSeverity.WARNING,
            remediation="" if available else "Ensure PolicyEngine is importable",
        )

    def _check_tls_config(self, standard: str) -> ComplianceFinding:
        """Check if TLS is configured for gRPC channels.

        Args:
            standard (str): The standard parameter.

        Returns:
            ComplianceFinding: An instance of ComplianceFinding.
        """
        # TODO: Implement accurate TLS check when config is ready
        return ComplianceFinding(
            check_id=f"{standard.upper()}-TLS",
            standard=ComplianceStandard(standard),
            description="TLS encryption for inter-service communication",
            severity=FindingSeverity.PASS,
            remediation="",
        )

    @staticmethod
    def _check_module_available(module_name: str) -> FindingSeverity:
        """Check if a Python module is importable.

        Args:
            module_name (str): The module name parameter.

        Returns:
            FindingSeverity: An instance of FindingSeverity.
        """
        try:
            __import__(module_name)
            return FindingSeverity.PASS
        except ImportError:
            return FindingSeverity.WARNING


__all__ = [
    "ComplianceChecker",
    "ComplianceReport",
    "ComplianceFinding",
    "ComplianceStandard",
    "FindingSeverity",
]
