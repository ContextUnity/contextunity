"""Public compliance report models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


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
        """Set a UTC timestamp when the caller did not provide one."""
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()

    @property
    def passed(self) -> bool:
        """Whether no critical finding was reported."""
        return all(finding.severity != FindingSeverity.CRITICAL for finding in self.findings)

    @property
    def critical_count(self) -> int:
        """Count critical findings."""
        return sum(1 for finding in self.findings if finding.severity == FindingSeverity.CRITICAL)

    @property
    def warning_count(self) -> int:
        """Count warning findings."""
        return sum(1 for finding in self.findings if finding.severity == FindingSeverity.WARNING)

    def summary(self) -> str:
        """Generate a human-readable summary."""
        total = len(self.findings)
        passed = sum(1 for finding in self.findings if finding.severity == FindingSeverity.PASS)
        status = "✅ PASSED" if self.passed else "❌ FAILED"
        return (
            f"Compliance Report ({status})\n"
            f"Standards: {', '.join(self.standards)}\n"
            f"Score: {self.overall_score:.0%} ({passed}/{total} checks passed)\n"
            f"Critical: {self.critical_count}, Warnings: {self.warning_count}"
        )
