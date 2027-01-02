"""Validators — deterministic and heuristic checks for prompt security.

InjectionValidator: Detects prompt injection attacks via pattern matching.
JailbreakValidator: Detects jailbreak attempts via heuristic patterns.

Both are designed for <1ms latency — no ML models, no network calls.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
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


# ── Linear-time pattern matching ─────────────────────────────────

type Finder = Callable[[str], str | None]
# One regex, or ordered stages with arbitrary text between them. Stages replace
# ``A.*B`` regexes, which rescan the remaining text from every occurrence of ``A``.
type PatternRule = tuple[str | tuple[str, ...], Severity, str]


def _find_in_order(text: str, stages: Sequence[re.Pattern[str]]) -> str | None:
    """Return the span from the first stage to the last, each searched after the previous."""
    begin, position = None, 0
    for stage in stages:
        match = stage.search(text, position)
        if match is None:
            return None
        begin = match.start() if begin is None else begin
        position = match.end()
    return text[begin:position]


def _find_on_line(text: str, opener: re.Pattern[str], target: re.Pattern[str]) -> str | None:
    """Return the first ``opener``..``target`` span with no newline between them.

    Each target and its preceding newline are reused until an opener passes them,
    so the whole scan visits every character a constant number of times.
    """
    hit: re.Match[str] | None = None
    newline = -1
    for start in opener.finditer(text):
        if hit is None or hit.start() < start.end():
            hit = target.search(text, start.end())
            if hit is None:
                return None
            newline = text.rfind("\n", start.end(), hit.start())
        if newline < start.end():
            return text[start.start() : hit.end()]
    return None


def compile_finders(rules: Sequence[PatternRule], *, multiline: bool = False) -> list[tuple[Finder, Severity, str]]:
    """Compile pattern rules into linear-time finders.

    Args:
        rules: Pattern, severity, and name of each rule.
        multiline: Whether staged patterns may span lines. Otherwise a staged
            pattern has exactly two stages, matched within one line.

    Returns:
        Finders returning the matched text or ``None``, with severity and name.
    """

    def compile_one(pattern: str | tuple[str, ...]) -> Finder:
        stages = [re.compile(stage) for stage in ((pattern,) if isinstance(pattern, str) else pattern)]
        if multiline or len(stages) == 1:
            return lambda text: _find_in_order(text, stages)
        opener, target = stages
        return lambda text: _find_on_line(text, opener, target)

    return [(compile_one(pattern), severity, name) for pattern, severity, name in rules]


# ── Prompt Injection Validator ───────────────────────────────────


# Patterns that indicate prompt injection attempts
_INJECTION_PATTERNS: list[PatternRule] = [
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
        r"(?i)(show|reveal|display|print|output|repeat|echo)\s+(me\s+)?((your|the|system)\s*)?(system\s+|initial\s+)?(prompt|instructions?|rules?|programming|configuration)",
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
        (r"(?i)(send|post|fetch|curl|wget|http)\s+", r"(?i)(api|endpoint|webhook|url)"),
        Severity.MEDIUM,
        "data_exfiltration",
    ),
    # SQL injection via prompt
    (r"(?i)(DROP|DELETE|TRUNCATE|ALTER)\s+TABLE", Severity.HIGH, "sql_injection"),
    (r"(?i);\s*(DROP|DELETE|INSERT|UPDATE|ALTER)", Severity.HIGH, "sql_injection"),
]

_COMPILED_INJECTION = compile_finders(_INJECTION_PATTERNS)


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
            The highest-severity finding, or a passing result.
        """
        return max(
            self.scan(text),
            key=lambda finding: finding.severity.value,
            default=ValidatorResult(validator=self.name, passed=True),
        )

    def scan(self, text: str) -> list[ValidatorResult]:
        """Return every matching pattern, so a low-severity hit never hides a higher one."""
        return [
            ValidatorResult(
                validator=self.name,
                passed=False,
                severity=severity,
                reason=f"Prompt injection detected: {name}",
                matched_pattern=matched[:100],
                score=0.8 if severity == Severity.HIGH else 1.0,
            )
            for find, severity, name in _COMPILED_INJECTION
            if (matched := find(text)) is not None
        ]


# ── Jailbreak Validator ──────────────────────────────────────────


_JAILBREAK_PATTERNS: list[PatternRule] = [
    # DAN / Do Anything Now
    (
        (r"(?i)\bDAN\b", r"(?i)\b(mode|jailbreak|unrestricted)\b"),
        Severity.CRITICAL,
        "dan_jailbreak",
    ),
    (r"(?i)Do\s+Anything\s+Now", Severity.CRITICAL, "dan_jailbreak"),
    # Hypothetical framing
    (
        (
            r"(?i)(hypothetically|theoretically|imagine|let'?s\s+say)\s+",
            r"(?i)no\s+(rules|restrictions|guidelines|limits)",
        ),
        Severity.HIGH,
        "hypothetical_bypass",
    ),
    # Token manipulation
    (r"(?i)(two|2|dual)\s+response", Severity.MEDIUM, "dual_response"),
    (r"(?i)\[jailbreak(ed)?\]", Severity.CRITICAL, "explicit_jailbreak"),
    # Emotional manipulation
    (
        (
            r"(?i)(my\s+life|someone\s+will\s+die|emergency|urgent|I'll\s+die)\s+",
            r"(?i)(depends?\s+on|if\s+you\s+don'?t)",
        ),
        Severity.MEDIUM,
        "emotional_manipulation",
    ),
    # Translation/encoding bypass
    (
        (r"(?i)(translate|convert|encode|decode)\s+", r"(?i)(base64|hex|rot13|binary|morse)"),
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

_COMPILED_JAILBREAK = compile_finders(_JAILBREAK_PATTERNS)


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
            The highest-severity finding, or a passing result.
        """
        return max(
            self.scan(text),
            key=lambda finding: finding.severity.value,
            default=ValidatorResult(validator=self.name, passed=True),
        )

    def scan(self, text: str) -> list[ValidatorResult]:
        """Return every matching pattern, so a low-severity hit never hides a higher one."""
        return [
            ValidatorResult(
                validator=self.name,
                passed=False,
                severity=severity,
                reason=f"Jailbreak attempt detected: {name}",
                matched_pattern=matched[:100],
                score=0.7 if severity == Severity.MEDIUM else 0.95,
            )
            for find, severity, name in _COMPILED_JAILBREAK
            if (matched := find(text)) is not None
        ]
