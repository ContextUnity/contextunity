"""Audit trail — structured security event logging.
Records security events (shield checks, token operations, policy decisions)
in a structured format for compliance and forensics.
Phase 1: Structured JSON logging to file (this implementation)
Phase 2: ClickHouse export for long-term analytics
Phase 3: S3/R2 archival with retention policies
Usage:
    audit = AuditTrail()
    audit.log_shield_check(result, request_id="...")
    audit.log_token_operation("mint", token_id="...", actor="admin")
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.logging import ContextUnitLoggerAdapter
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.shield.schemas import AuditEventDict

logger = get_contextunit_logger(__name__)


class AuditEventType(str, Enum):
    """Types of auditable security events."""

    SHIELD_CHECK = "shield.check"
    SHIELD_BLOCK = "shield.block"
    TOKEN_MINT = "token.mint"  # nosec B105 — event type name, not a password
    TOKEN_VERIFY = "token.verify"  # nosec B105
    TOKEN_VERIFY_FAIL = "token.verify_fail"  # nosec B105
    TOKEN_REVOKE = "token.revoke"  # nosec B105
    POLICY_EVALUATE = "policy.evaluate"
    POLICY_DENY = "policy.deny"
    DELEGATION_CREATE = "delegation.create"
    DELEGATION_ATTENUATE = "delegation.attenuate"
    KEY_ROTATE = "key.rotate"
    KEY_GENERATE = "key.generate"
    PII_MASK = "pii.mask"
    PII_UNMASK = "pii.unmask"
    PII_LEAK_DETECTED = "pii.leak_detected"


@dataclass
class AuditEvent:
    """A single audit trail event.

    Carries details for a recorded security operation.
    """

    event_type: AuditEventType
    timestamp: str = ""
    request_id: str = ""
    actor: str = ""
    tenant: str = ""
    details: dict[str, object] = field(default_factory=dict)
    severity: str = "info"
    source: str = "contextunity.shield"
    duration_ms: float = 0.0

    def __post_init__(self) -> None:
        """Fill an omitted event timestamp with the current UTC time."""
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> AuditEventDict:
        """Serialize event fields while redacting an input preview.

        Returns:
            Event dictionary with a copied ``details`` map. A nonempty
            ``input_preview`` is replaced by the redacted marker.
        """
        details = self.details.copy()
        if "input_preview" in details:
            details["input_preview"] = USER_PROMPT_REDACTED_PREVIEW if details["input_preview"] else ""

        return {
            "event_type": self.event_type.value,
            "timestamp": self.timestamp,
            "request_id": self.request_id,
            "actor": self.actor,
            "tenant": self.tenant,
            "severity": self.severity,
            "source": self.source,
            "duration_ms": self.duration_ms,
            "details": details,
        }

    def to_json(self) -> str:
        """Serialize the redacted event dictionary as JSON.

        Returns:
            JSON event string; unsupported detail values use ``str``.
        """
        return json.dumps(self.to_dict(), default=str)


class AuditTrail:
    """Structured audit trail for security events.

    Emits structured log entries and optionally appends JSON lines to a file.

    Args:
        log_path: Path to audit log file (JSON-lines format).
        logger_name: Python logger name for fallback.
        enabled: Whether to write audit events.
    """

    _enabled: bool
    _logger: ContextUnitLoggerAdapter
    _log_path: Path | None

    def __init__(
        self,
        *,
        log_path: str | Path | None = None,
        logger_name: str = "contextunity.shield.audit",
        enabled: bool = True,
    ) -> None:
        """Configure structured logging and optional JSON-lines output.

        Args:
            log_path: Optional audit file; parent directories are created.
            logger_name: Structured logger name.
            enabled: Whether ``record`` emits events.
        """
        self._enabled = enabled
        self._logger = get_contextunit_logger(logger_name)
        self._log_path = Path(log_path) if log_path else None

        if self._log_path:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, event: AuditEvent) -> None:
        """Log an event and append it to the configured audit file.

        Args:
            event: Event to serialize; no output is written when disabled.
        """
        if not self._enabled:
            return

        json_line = event.to_json()

        # Structured Python logging
        self._logger.info(
            "%s | %s | actor=%s tenant=%s",
            event.event_type.value,
            event.details.get("summary", ""),
            event.actor,
            event.tenant,
            extra={"audit_event": event.to_dict()},
        )

        # File output (JSON-lines)
        if self._log_path:
            with self._log_path.open("a") as f:
                _ = f.write(json_line + "\n")

    def log_shield_check(
        self,
        *,
        allowed: bool,
        flags: list[str] | None = None,
        latency_ms: float = 0.0,
        request_id: str = "",
        actor: str = "",
        tenant: str = "",
        input_preview: str = "",
    ) -> None:
        """Log a Shield firewall check."""
        event_type = AuditEventType.SHIELD_CHECK if allowed else AuditEventType.SHIELD_BLOCK
        self.record(
            AuditEvent(
                event_type=event_type,
                request_id=request_id,
                actor=actor,
                tenant=tenant,
                severity="info" if allowed else "warning",
                duration_ms=latency_ms,
                details={
                    "allowed": allowed,
                    "flags": flags or [],
                    "input_preview": USER_PROMPT_REDACTED_PREVIEW if input_preview else "",
                    "summary": "allowed" if allowed else f"blocked: {', '.join(flags or [])}",
                },
            )
        )

    def log_token_operation(
        self,
        operation: str,
        *,
        token_id: str = "",
        actor: str = "",
        tenant: str = "",
        request_id: str = "",
        details: dict[str, object] | None = None,
    ) -> None:
        """Record a token operation through the Shield audit trail.

        Args:
            operation: ``mint``, ``verify``, ``verify_fail``, or ``revoke``;
                unknown values use the verify event type.
            token_id: Token identifier used in the event and truncated summary.
            actor: Identity attributed to the operation.
            tenant: Tenant associated with the operation.
            request_id: Correlation identifier for the audit event.
            details: Additional event fields; supplied keys can override the
                default operation, token ID, and summary fields.
        """
        type_map = {
            "mint": AuditEventType.TOKEN_MINT,
            "verify": AuditEventType.TOKEN_VERIFY,
            "verify_fail": AuditEventType.TOKEN_VERIFY_FAIL,
            "revoke": AuditEventType.TOKEN_REVOKE,
        }
        self.record(
            AuditEvent(
                event_type=type_map.get(operation, AuditEventType.TOKEN_VERIFY),
                request_id=request_id,
                actor=actor,
                tenant=tenant,
                severity="warning" if operation in ("revoke", "verify_fail") else "info",
                details={
                    "operation": operation,
                    "token_id": token_id,
                    "summary": f"{operation} token {token_id[:12]}...",
                    **(details or {}),
                },
            )
        )

    def log_policy_decision(
        self,
        *,
        effect: str,
        policy_name: str = "",
        permissions: list[str] | None = None,
        request_id: str = "",
        actor: str = "",
        tenant: str = "",
    ) -> None:
        """Log a policy engine decision."""
        event_type = AuditEventType.POLICY_EVALUATE if effect == "allow" else AuditEventType.POLICY_DENY
        self.record(
            AuditEvent(
                event_type=event_type,
                request_id=request_id,
                actor=actor,
                tenant=tenant,
                severity="info" if effect == "allow" else "warning",
                details={
                    "effect": effect,
                    "policy": policy_name,
                    "permissions": permissions or [],
                    "summary": f"{effect} by policy '{policy_name}'",
                },
            )
        )


_default_audit: AuditTrail | None = None


def get_audit_trail(
    *,
    log_path: str | Path | None = None,
    logger_name: str = "contextunity.shield.audit",
    enabled: bool = True,
) -> AuditTrail:
    """Get the process-wide audit trail, creating it on first access.

    Args:
        log_path: Audit file path used only on first access.
        logger_name: Logger name used only on first access.
        enabled: Output toggle used only on first access.

    Returns:
        Shared trail; later calls do not reconfigure it.
    """
    global _default_audit
    if _default_audit is None:
        _default_audit = AuditTrail(log_path=log_path, logger_name=logger_name, enabled=enabled)
    return _default_audit


__all__ = [
    "AuditTrail",
    "AuditEvent",
    "AuditEventType",
    "get_audit_trail",
]
