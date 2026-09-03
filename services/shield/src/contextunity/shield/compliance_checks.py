"""Shield configuration and capability compliance checks."""

from __future__ import annotations

import importlib.util

from contextunity.shield.compliance_models import ComplianceFinding, ComplianceStandard, FindingSeverity
from contextunity.shield.config import load_shield_config


def check_encryption_config(standard: str) -> ComplianceFinding:
    """Report whether Shield encryption key material is configured."""
    has_key = bool(load_shield_config().shield_encryption_key)
    return ComplianceFinding(
        check_id=f"{standard.upper()}-ENC",
        standard=ComplianceStandard(standard),
        description="Encryption key configured",
        severity=FindingSeverity.PASS if has_key else FindingSeverity.WARNING,
        remediation="Set SHIELD_ENCRYPTION_KEY environment variable" if not has_key else "",
    )


def check_signing_enabled(standard: str) -> ComplianceFinding:
    """Report whether the shared signing secret is configured."""
    from contextunity.core.config import get_core_config

    secret = get_core_config().security.project_secret
    return ComplianceFinding(
        check_id=f"{standard.upper()}-SIGN",
        standard=ComplianceStandard(standard),
        description="Token signing enabled",
        severity=FindingSeverity.PASS if secret else FindingSeverity.CRITICAL,
        remediation="Set CU_PROJECT_SECRET" if not secret else "",
    )


def check_audit_logging(standard: str) -> ComplianceFinding:
    """Report whether Shield audit logging has a configured destination."""
    audit_path = getattr(load_shield_config(), "shield_audit_log_path", "")
    return ComplianceFinding(
        check_id=f"{standard.upper()}-AUDIT",
        standard=ComplianceStandard(standard),
        description="Audit logging configured",
        severity=FindingSeverity.PASS if audit_path else FindingSeverity.WARNING,
        remediation="Set SHIELD_AUDIT_LOG_PATH for compliance audit trail" if not audit_path else "",
    )


def check_key_management(standard: str) -> ComplianceFinding:
    """Report whether key-management secret material is configured."""
    from contextunity.core.config import get_core_config

    has_secret = bool(get_core_config().security.project_secret)
    return ComplianceFinding(
        check_id=f"{standard.upper()}-KEYMGMT",
        standard=ComplianceStandard(standard),
        description="Private key management",
        severity=FindingSeverity.PASS if has_secret else FindingSeverity.CRITICAL,
        remediation="" if has_secret else "Set CU_PROJECT_SECRET",
    )


def check_policy_engine(standard: str) -> ComplianceFinding:
    """Report whether the policy owner is importable."""
    available = importlib.util.find_spec("contextunity.shield.policy") is not None
    return ComplianceFinding(
        check_id=f"{standard.upper()}-POLICY",
        standard=ComplianceStandard(standard),
        description="Policy engine available",
        severity=FindingSeverity.PASS if available else FindingSeverity.WARNING,
        remediation="" if available else "Ensure PolicyEngine is importable",
    )


def module_available(module_name: str) -> FindingSeverity:
    """Report whether an optional compliance capability is importable."""
    try:
        __import__(module_name)
        return FindingSeverity.PASS
    except ImportError:
        return FindingSeverity.WARNING
