"""TLS transport evidence for Shield compliance reports."""

from __future__ import annotations

from contextunity.shield.compliance_models import ComplianceFinding, ComplianceStandard, FindingSeverity


def check_tls_config(standard: str) -> ComplianceFinding:
    """Report whether configured gRPC transport enables TLS."""
    from contextunity.core.config import get_core_config

    tls_enabled = get_core_config().tls_enabled
    return ComplianceFinding(
        check_id=f"{standard.upper()}-TLS",
        standard=ComplianceStandard(standard),
        description="TLS transport enabled in configured gRPC channels",
        severity=FindingSeverity.PASS if tls_enabled else FindingSeverity.WARNING,
        remediation="" if tls_enabled else "Enable TLS in the shared gRPC configuration",
        details={"configured": tls_enabled},
    )
