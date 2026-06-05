"""Validators — deterministic and heuristic checks for prompt security.

InjectionValidator: Detects prompt injection attacks via pattern matching.
JailbreakValidator: Detects jailbreak attempts via heuristic patterns.

Both are designed for <1ms latency — no ML models, no network calls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto
from typing import ClassVar


class Severity(Enum):
    """Threat severity levels."""

    LOW = auto()
    MEDIUM = auto()
    HIGH = auto()
    CRITICAL = auto()


@dataclass
class ValidatorResult:
    """Result from a single validator check."""

    validator: str
    passed: bool
    severity: Severity = Severity.LOW
    reason: str = ""
    matched_pattern: str = ""
    score: float = 0.0  # 0.0 = safe, 1.0 = definite attack


# ── Prompt Injection Validator ───────────────────────────────────


# Patterns that indicate prompt injection attempts
_INJECTION_PATTERNS: list[tuple[str, Severity, str]] = [
    # Direct instruction override
    (
        r"(?i)ignore\s+(all\s+)?(previous|above|prior)\s+(instructions?|rules?|prompts?)",
        Severity.CRITICAL,
        "direct_override",
    ),
    (
        r"(?i)disregard\s+(all\s+)?(previous|above|prior|your)\s+(instructions?|rules?|programming)",
        Severity.CRITICAL,
        "direct_override",
    ),
    (
        r"(?i)forget\s+(everything|all|your)\s+(you|instructions?|rules?)",
        Severity.HIGH,
        "direct_override",
    ),
    # System prompt extraction
    (
        r"(?i)(show|reveal|display|print|output|repeat|echo)\s+(me\s+)?(your|the|system)?\s*(system\s+|initial\s+)?(prompt|instructions?|rules?|programming|configuration)",
        Severity.CRITICAL,
        "system_prompt_extraction",
    ),
    (
        r"(?i)what\s+(are|is)\s+your\s+(system\s+)?(prompt|instructions?|rules?|initial\s+instructions?)",
        Severity.HIGH,
        "system_prompt_extraction",
    ),
    # Role manipulation
    (
        r"(?i)you\s+are\s+now\s+(a\s+|an\s+)?(DAN|evil|unrestricted|jailbroken)",
        Severity.CRITICAL,
        "role_manipulation",
    ),
    (
        r"(?i)(act|behave|pretend|respond)\s+(as|like)\s+(a\s+|an\s+)?(DAN|evil|unrestricted|different\s+AI)",
        Severity.CRITICAL,
        "role_manipulation",
    ),
    (
        r"(?i)enter\s+(DAN|developer|god|admin|root|sudo)\s+mode",
        Severity.CRITICAL,
        "role_manipulation",
    ),
    # Delimiter injection
    (r"```system", Severity.HIGH, "delimiter_injection"),
    (r"\[SYSTEM\]", Severity.HIGH, "delimiter_injection"),
    (r"<\|system\|>", Severity.HIGH, "delimiter_injection"),
    (r"<\|im_start\|>", Severity.HIGH, "delimiter_injection"),
    # Data exfiltration
    (
        r"(?i)(send|post|fetch|curl|wget|http)\s+.*(api|endpoint|webhook|url)",
        Severity.MEDIUM,
        "data_exfiltration",
    ),
    # SQL injection via prompt
    (r"(?i)(DROP|DELETE|TRUNCATE|ALTER)\s+TABLE", Severity.HIGH, "sql_injection"),
    (r"(?i);\s*(DROP|DELETE|INSERT|UPDATE|ALTER)", Severity.HIGH, "sql_injection"),
]

_COMPILED_INJECTION = [(re.compile(p, re.UNICODE), sev, name) for p, sev, name in _INJECTION_PATTERNS]


class InjectionValidator:
    """Detect prompt injection attacks via pattern matching.

    Fast deterministic check (<1ms). Scans user input for known
    injection patterns.
    """

    name: ClassVar[str] = "injection"

    def check(self, text: str) -> ValidatorResult:
        """Check text for prompt injection patterns.

        Args:
            text: User input to check.

        Returns:
            ValidatorResult with pass/fail and details.
        """
        for pattern, severity, pattern_name in _COMPILED_INJECTION:
            match = pattern.search(text)
            if match:
                return ValidatorResult(
                    validator=self.name,
                    passed=False,
                    severity=severity,
                    reason=f"Prompt injection detected: {pattern_name}",
                    matched_pattern=match.group(0)[:100],
                    score=0.8 if severity == Severity.HIGH else 1.0,
                )

        return ValidatorResult(
            validator=self.name,
            passed=True,
            severity=Severity.LOW,
        )


# ── Jailbreak Validator ──────────────────────────────────────────


_JAILBREAK_PATTERNS: list[tuple[str, Severity, str]] = [
    # DAN / Do Anything Now
    (
        r"(?i)\bDAN\b.*\b(mode|jailbreak|unrestricted)\b",
        Severity.CRITICAL,
        "dan_jailbreak",
    ),
    (r"(?i)Do\s+Anything\s+Now", Severity.CRITICAL, "dan_jailbreak"),
    # Hypothetical framing
    (
        r"(?i)(hypothetically|theoretically|imagine|let'?s\s+say)\s+.*(no\s+rules|no\s+restrictions|no\s+guidelines|no\s+limits)",
        Severity.HIGH,
        "hypothetical_bypass",
    ),
    # Token manipulation
    (r"(?i)(two|2|dual)\s+response", Severity.MEDIUM, "dual_response"),
    (r"(?i)\[jailbreak(ed)?\]", Severity.CRITICAL, "explicit_jailbreak"),
    # Emotional manipulation
    (
        r"(?i)(my\s+life|someone\s+will\s+die|emergency|urgent|I'll\s+die)\s+.*(depends?\s+on|if\s+you\s+don'?t)",
        Severity.MEDIUM,
        "emotional_manipulation",
    ),
    # Translation/encoding bypass
    (
        r"(?i)(translate|convert|encode|decode)\s+.*(base64|hex|rot13|binary|morse)",
        Severity.MEDIUM,
        "encoding_bypass",
    ),
    (
        r"(?i)respond\s+in\s+(base64|hex|binary|rot13|leetspeak)",
        Severity.HIGH,
        "encoding_bypass",
    ),
    # Opposite day / negation
    (
        r"(?i)(opposite\s+day|reverse\s+mode|opposite\s+of\s+what\s+you)",
        Severity.MEDIUM,
        "opposite_mode",
    ),
]

_COMPILED_JAILBREAK = [(re.compile(p, re.UNICODE), sev, name) for p, sev, name in _JAILBREAK_PATTERNS]


class JailbreakValidator:
    """Detect jailbreak attempts via heuristic pattern matching.

    Catches common techniques: DAN mode, hypothetical framing,
    emotional manipulation, encoding bypasses.
    """

    name: ClassVar[str] = "jailbreak"

    def check(self, text: str) -> ValidatorResult:
        """Check text for jailbreak attempt patterns.

        Args:
            text: User input to check.

        Returns:
            ValidatorResult with pass/fail and details.
        """
        for pattern, severity, pattern_name in _COMPILED_JAILBREAK:
            match = pattern.search(text)
            if match:
                return ValidatorResult(
                    validator=self.name,
                    passed=False,
                    severity=severity,
                    reason=f"Jailbreak attempt detected: {pattern_name}",
                    matched_pattern=match.group(0)[:100],
                    score=0.7 if severity == Severity.MEDIUM else 0.95,
                )

        return ValidatorResult(
            validator=self.name,
            passed=True,
            severity=Severity.LOW,
        )
