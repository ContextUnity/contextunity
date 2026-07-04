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
from contextunity.shield.firewall.normalize import normalize_for_scan
from contextunity.shield.firewall.validators import (
    InjectionValidator,
    JailbreakValidator,
    Severity,
    ValidatorResult,
)

logger = get_contextunit_logger(__name__)


@dataclass
class ShieldResult:
    """Aggregated results and decisions from all executed Shield validators.

    Attributes:
        allowed: True if the input successfully passed all security validators.
        reason: Summary description of the validation failure, empty if passed.
        flags: List of individual validator results that failed.
        latency_ms: Total processing time in milliseconds.
        severity: The maximum severity category found among the failures.
    """

    allowed: bool = True
    reason: str = ""
    flags: list[ValidatorResult] = field(default_factory=list)
    latency_ms: float = 0.0
    severity: Severity = Severity.LOW

    @property
    def blocked(self) -> bool:
        """Indicate whether the request was blocked by any active validator.

        Returns:
            True if one or more validators flagged the input, else False.
        """
        return not self.allowed


class Shield:
    _fail_closed: bool
    """Unified AI firewall orchestrating security validators for prompt evaluation.

    Configurable security filter that processes user prompts and RAG contexts
    to prevent prompt injections and jailbreaks.
    """

    def __init__(
        self,
        *,
        injection_enabled: bool = True,
        jailbreak_enabled: bool = True,
        fail_closed: bool = True,
    ) -> None:
        """Initialize the Shield instance.

        Args:
            injection_enabled: Whether to check inputs for prompt injection attacks.
            jailbreak_enabled: Whether to check inputs for LLM jailbreak attempts.
            fail_closed: If True, block requests on internal validator errors
                (recommended default for safe operations).
        """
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
        """Evaluate the provided user input and context against active security rules.

        Combines the inputs and sequential-scans them with all configured validators.

        Args:
            user_input: The user's query or instruction string.
            context: Supplemental retrieved text or memory prompt context.

        Returns:
            A ShieldResult capturing the final allow/block decision and metrics.
        """
        start = time.monotonic()
        result = ShieldResult()
        full_text = f"{user_input}\n{context}" if context else user_input

        # Scan the raw text AND an evasion-normalized variant. Some patterns (e.g.
        # delimiter injection like <|im_start|>) only survive in the raw form, so
        # we keep both rather than replacing raw with normalized. Flags are deduped
        # per validator by reason so a hit in both variants counts once.
        scan_texts = [full_text]
        normalized = normalize_for_scan(full_text)
        if normalized != full_text:
            scan_texts.append(normalized)

        for validator in self._validators:
            try:
                seen_reasons: set[str] = set()
                for scan_text in scan_texts:
                    vr = validator.check(scan_text)
                    if not vr.passed and vr.reason not in seen_reasons:
                        seen_reasons.add(vr.reason)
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
        """Validate input and raise ShieldBlockedError immediately if blocked.

        Args:
            user_input: The user's query or instruction string.
            context: Supplemental retrieved text or memory prompt context.

        Returns:
            The ShieldResult if the request is allowed.

        Raises:
            ShieldBlockedError: If the input is flagged by any active validator.
        """
        result = self.check(user_input, context)
        if result.blocked:
            raise ShieldBlockedError(result)
        return result


class ShieldBlockedError(SecurityError):
    result: ShieldResult
    """Raised when the AI Firewall determines a request is unsafe.

    Inherits from SecurityError, enabling gRPC interceptors to cleanly map
    this exception to a PERMISSION_DENIED gRPC status code.
    """

    code: str = "SHIELD_BLOCKED"

    def __init__(self, result: ShieldResult) -> None:
        """Initialize the ShieldBlockedError exception.

        Args:
            result: The ShieldResult containing the block details.
        """
        self.result = result
        super().__init__(message=f"Request blocked: {result.reason}")
