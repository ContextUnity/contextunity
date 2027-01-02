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
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.firewall.normalize import normalize_for_scan
from contextunity.shield.firewall.validators import (
    InjectionValidator,
    JailbreakValidator,
    Severity,
    ValidatorResult,
)

logger = get_contextunit_logger(__name__)

DEFAULT_MAX_INPUT_CHARS = 100_000


@dataclass
class ShieldResult:
    """Aggregated results and decisions from all executed Shield validators.

    Attributes:
        allowed: True if no finding reached the blocking severity threshold.
        reason: Summary description of the findings when blocked, else empty.
        flags: All findings, including those below the blocking threshold.
        latency_ms: Total processing time in milliseconds.
        severity: The maximum severity category found among the findings.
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
            True if a finding reached the blocking threshold, else False.
        """
        return not self.allowed


class Shield:
    """Unified AI firewall orchestrating security validators for prompt evaluation.

    Configurable security filter that processes user prompts and RAG contexts
    to prevent prompt injections and jailbreaks.
    """

    _fail_closed: bool
    _max_input_chars: int
    _block_threshold: Severity

    def __init__(
        self,
        *,
        injection_enabled: bool = True,
        jailbreak_enabled: bool = True,
        fail_closed: bool = True,
        max_input_chars: int = DEFAULT_MAX_INPUT_CHARS,
        block_threshold: Severity = Severity.HIGH,
    ) -> None:
        """Initialize the Shield instance.

        Args:
            injection_enabled: Whether to check inputs for prompt injection attacks.
            jailbreak_enabled: Whether to check inputs for LLM jailbreak attempts.
            fail_closed: If True, block requests on internal validator errors
                (recommended default for safe operations).
            max_input_chars: Largest accepted combined length of input and context.
            block_threshold: Lowest finding severity that blocks a request.

        Raises:
            ConfigurationError: If ``max_input_chars`` is not positive.
        """
        if max_input_chars <= 0:
            raise ConfigurationError("Shield max_input_chars must be positive")
        self._fail_closed = fail_closed
        self._max_input_chars = max_input_chars
        self._block_threshold = block_threshold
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

        Raises:
            ShieldValidationError: If the input exceeds the size cap, either as
                received or after Unicode normalization expands it.
        """
        start = time.monotonic()
        if len(user_input) + len(context) > self._max_input_chars:
            raise ShieldValidationError(f"Scan input exceeds {self._max_input_chars} characters")
        result = ShieldResult()
        full_text = f"{user_input}\n{context}" if context else user_input

        # Scan the raw text AND an evasion-normalized variant. Some patterns (e.g.
        # delimiter injection like <|im_start|>) only survive in the raw form, so
        # we keep both rather than replacing raw with normalized. Flags are deduped
        # per validator by reason so a hit in both variants counts once.
        scan_texts = [full_text]
        # The joining newline is not input, so it does not count against the cap.
        nfkc_limit = self._max_input_chars + (1 if context else 0)

        def check_nfkc_length(nfkc_length: int) -> None:
            if nfkc_length > nfkc_limit:
                raise ShieldValidationError(f"Normalized scan input exceeds {self._max_input_chars} characters")

        normalized = normalize_for_scan(full_text, check_nfkc_length=check_nfkc_length)
        if normalized != full_text:
            scan_texts.append(normalized)

        for validator in self._validators:
            # Keep the worst finding per reason: a reason can carry several severities.
            findings: dict[str, ValidatorResult] = {}
            try:
                for finding in (f for scan_text in scan_texts for f in validator.scan(scan_text)):
                    known = findings.get(finding.reason)
                    if known is None or finding.severity.value > known.severity.value:
                        findings[finding.reason] = finding
            except Exception as e:
                logger.error("Validator %s failed: %s", validator.name, e)
                if self._fail_closed:
                    reason = f"Validator error: {e}"
                    findings[reason] = ValidatorResult(
                        validator=validator.name,
                        passed=False,
                        severity=Severity.CRITICAL,
                        reason=reason,
                    )
            result.flags.extend(findings.values())

        if result.flags:
            result.severity = max((flag.severity for flag in result.flags), key=lambda severity: severity.value)
            if result.severity.value >= self._block_threshold.value:
                result.allowed = False
                result.reason = "; ".join(flag.reason for flag in result.flags)

        result.latency_ms = (time.monotonic() - start) * 1000

        if not result.allowed:
            logger.warning(
                "Shield BLOCKED (%.1fms, %s): %s",
                result.latency_ms,
                result.severity.name,
                result.reason,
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
            ShieldBlockedError: If a finding reaches the blocking threshold.
            ShieldValidationError: If the input exceeds the size cap.
        """
        result = self.check(user_input, context)
        if result.blocked:
            raise ShieldBlockedError(result)
        return result


class ShieldBlockedError(SecurityError):
    """Raised when the AI Firewall determines a request is unsafe.

    Inherits from SecurityError, enabling gRPC interceptors to cleanly map
    this exception to a PERMISSION_DENIED gRPC status code.
    """

    result: ShieldResult

    code: str = "SHIELD_BLOCKED"

    def __init__(self, result: ShieldResult) -> None:
        """Initialize the ShieldBlockedError exception.

        Args:
            result: The ShieldResult containing the block details.
        """
        self.result = result
        super().__init__(message=f"Request blocked: {result.reason}")
