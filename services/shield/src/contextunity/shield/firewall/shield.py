"""Shield — unified AI firewall.

The main entry point for contextunity.shield security checks.
Orchestrates multiple validators and returns a single decision.

Usage:
    shield = Shield()
    result = shield.check(user_input="...", context="...")
    if not result.allowed:
        log_blocked(result)
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.shield.firewall.validators import (
    InjectionValidator,
    JailbreakValidator,
    Severity,
    ValidatorResult,
)

logger = get_contextunit_logger(__name__)


@dataclass
class ShieldResult:
    """Aggregated result from all Shield validators.

    Attributes:
        allowed: Whether the input is safe to process.
        reason: Human-readable reason if blocked.
        flags: List of triggered validator results.
        latency_ms: Total processing time in milliseconds.
        severity: Highest severity from all flags.
    """

    allowed: bool = True
    reason: str = ""
    flags: list[ValidatorResult] = field(default_factory=list)
    latency_ms: float = 0.0
    severity: Severity = Severity.LOW

    @property
    def blocked(self) -> bool:
        return not self.allowed


class Shield:
    """Unified AI firewall — orchestrates all security validators.

    Args:
        injection_enabled: Enable prompt injection detection.
        jailbreak_enabled: Enable jailbreak attempt detection.
        fail_closed: If True, block on any validation error (safe default).
    """

    def __init__(
        self,
        *,
        injection_enabled: bool = True,
        jailbreak_enabled: bool = True,
        fail_closed: bool = True,
    ) -> None:
        self._fail_closed = fail_closed
        self._validators: list[InjectionValidator | JailbreakValidator] = []

        if injection_enabled:
            self._validators.append(InjectionValidator())
        if jailbreak_enabled:
            self._validators.append(JailbreakValidator())

    def check(
        self,
        user_input: str,
        context: str = "",
    ) -> ShieldResult:
        """Run all validators against user input and context.

        Args:
            user_input: The user's message/query.
            context: Additional context (e.g. RAG-retrieved text).

        Returns:
            ShieldResult with allow/block decision and details.
        """
        start = time.monotonic()
        result = ShieldResult()
        full_text = f"{user_input}\n{context}" if context else user_input

        for validator in self._validators:
            try:
                vr = validator.check(full_text)
                if not vr.passed:
                    result.flags.append(vr)
                    if vr.severity.value > result.severity.value:
                        result.severity = vr.severity
            except Exception as e:
                logger.error("Validator %s failed: %s", validator.name, e)
                if self._fail_closed:
                    result.flags.append(
                        ValidatorResult(
                            validator=validator.name,
                            passed=False,
                            severity=Severity.HIGH,
                            reason=f"Validator error: {e}",
                        )
                    )

        # Decision: block if any validator flagged
        if result.flags:
            result.allowed = False
            reasons = [f.reason for f in result.flags]
            result.reason = "; ".join(reasons)

        result.latency_ms = (time.monotonic() - start) * 1000

        if not result.allowed:
            logger.warning(
                "Shield BLOCKED (%.1fms, %s): %s | input: %s",
                result.latency_ms,
                result.severity.name,
                result.reason,
                user_input[:100],
            )

        return result

    def filter_or_raise(
        self,
        user_input: str,
        context: str = "",
    ) -> ShieldResult:
        """Check and raise ShieldBlockedError if blocked.

        Convenience method for use in request pipelines.
        """
        result = self.check(user_input, context)
        if result.blocked:
            raise ShieldBlockedError(result)
        return result


class ShieldBlockedError(SecurityError):
    """Raised when Shield blocks a request.

    Inherits from contextunity.core.exceptions.SecurityError so that gRPC error
    handlers map this to PERMISSION_DENIED automatically.
    """

    code: str = "SHIELD_BLOCKED"

    def __init__(self, result: ShieldResult) -> None:
        self.result = result
        super().__init__(message=f"Request blocked: {result.reason}")
