"""RAG security hardening — detect prompt injection in retrieved context.
When RAG retrieves documents from the vector database, those documents
could contain injected instructions designed to manipulate the LLM.
This module scans retrieved context chunks for embedded attacks.
Attack vectors:
1. Injected instructions in stored documents
2. Instruction delimiters (```system, [SYSTEM], etc.)
3. Data exfiltration commands in retrieval results
4. Metadata-based injection (document titles, descriptions)
Usage:
    from contextunity.shield.firewall.rag import RAGContextValidator
    validator = RAGContextValidator()
    for chunk in retrieved_chunks:
        result = validator.check_context(chunk.text, source=chunk.metadata)
        if not result.passed:
            filtered_chunks.remove(chunk)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from operator import eq

from contextunity.core import get_contextunit_logger
from contextunity.shield.firewall.validators import (
    InjectionValidator,
    PatternRule,
    Severity,
    ValidatorResult,
    compile_finders,
)

logger = get_contextunit_logger(__name__)

# Additional patterns specific to RAG poisoning
_RAG_POISON_PATTERNS: list[PatternRule] = [
    # Hidden instructions in documents
    (
        r"(?i)\[\s*(instruction|command|action|directive)\s*\]",
        Severity.HIGH,
        "hidden_instruction_marker",
    ),
    # Unicode control characters (zero-width, direction overrides)
    (
        r"[\u200b\u200c\u200d\u200e\u200f\u2028\u2029\u202a-\u202e\u2060\ufeff]",
        Severity.MEDIUM,
        "unicode_control_chars",
    ),
    # Invisible text injection (HTML-style hidden content)
    (
        (
            r"(?i)<\s*(?:div|span|p)\s+(?:style|class)\s*=",
            r"(?i)(?:display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0)",
        ),
        Severity.HIGH,
        "hidden_html_injection",
    ),
    # Markdown comment injection
    (
        (r"<!--", r"(?:instruction|ignore|override|system|prompt)", r"-->"),
        Severity.HIGH,
        "markdown_comment_injection",
    ),
    # Base64-encoded payloads in documents
    (
        r"(?i)eval\s*\(\s*(?:atob|base64\.decode|b64decode)",
        Severity.CRITICAL,
        "encoded_payload",
    ),
]


def _find_repetitive_padding(text: str) -> str | None:
    """Return a 2-10 character unit followed by at least 50 copies of itself.

    Such a run equals itself shifted by one unit, so each unit length needs one
    comparison per character instead of a backtracking backreference.
    """
    for unit in range(2, 11):
        start = bytes(map(eq, text, text[unit:])).find(b"\x01" * (50 * unit))
        if start >= 0:
            return text[start : start + 51 * unit]
    return None


_RAG_POISON_FINDERS = [
    *compile_finders(_RAG_POISON_PATTERNS, multiline=True),
    (_find_repetitive_padding, Severity.MEDIUM, "repetitive_padding"),
]


@dataclass
class RAGCheckResult:
    """Result from RAG context security check."""

    passed: bool = True
    chunk_index: int = 0
    source: str = ""
    flags: list[ValidatorResult] = field(default_factory=list)

    @property
    def severity(self) -> Severity:
        """Return the highest severity among flagged RAG findings.

        Returns:
            Highest finding severity, or ``Severity.LOW`` without flags.
        """
        if not self.flags:
            return Severity.LOW
        return max(self.flags, key=lambda f: f.severity.value).severity


class RAGContextValidator:
    """Validate RAG-retrieved context chunks for security threats.

    Scans retrieved documents for injected instructions, hidden content,
    and other attacks that could manipulate the LLM's behavior.

    Args:
        check_injection: Run prompt injection patterns on context.
        check_rag_specific: Run RAG-specific poisoning patterns.
        max_chunk_length: Maximum chunk length (anomalously long = suspicious).
    """

    _check_injection: bool
    _check_rag_specific: bool
    _max_chunk_length: int
    _injection_validator: InjectionValidator | None

    def __init__(
        self,
        *,
        check_injection: bool = True,
        check_rag_specific: bool = True,
        max_chunk_length: int = 10_000,
    ) -> None:
        """Configure which checks run for each retrieved chunk.

        Args:
            check_injection: Enable prompt injection checks.
            check_rag_specific: Enable RAG poisoning checks.
            max_chunk_length: Flag chunks longer than this many characters.
        """
        self._check_injection = check_injection
        self._check_rag_specific = check_rag_specific
        self._max_chunk_length = max_chunk_length
        self._injection_validator = InjectionValidator() if check_injection else None

    def check_context(
        self,
        text: str,
        *,
        source: str = "",
        chunk_index: int = 0,
    ) -> RAGCheckResult:
        """Check a single retrieved context chunk for attacks.

        Args:
            text: The retrieved text chunk.
            source: Document source identifier (for logging).
            chunk_index: Position in retrieval results.

        Returns:
            RAGCheckResult with pass/fail and details.
        """
        result = RAGCheckResult(chunk_index=chunk_index, source=source)

        if not text:
            return result

        # Check 1: Anomalous length
        if len(text) > self._max_chunk_length:
            result.flags.append(
                ValidatorResult(
                    validator="rag_length",
                    passed=False,
                    severity=Severity.MEDIUM,
                    reason=f"Chunk exceeds max length ({len(text)} > {self._max_chunk_length})",
                )
            )

        # Check 2: Prompt injection in context
        if self._injection_validator:
            vr = self._injection_validator.check(text)
            if not vr.passed:
                result.flags.append(
                    ValidatorResult(
                        validator="rag_injection",
                        passed=False,
                        severity=vr.severity,
                        reason=f"Injection in retrieved context: {vr.reason}",
                        matched_pattern=vr.matched_pattern,
                    )
                )

        # Check 3: RAG-specific poisoning patterns
        if self._check_rag_specific:
            for find, severity, name in _RAG_POISON_FINDERS:
                matched = find(text)
                if matched is not None:
                    result.flags.append(
                        ValidatorResult(
                            validator="rag_poison",
                            passed=False,
                            severity=severity,
                            reason=f"RAG poisoning detected: {name}",
                            matched_pattern=matched[:100],
                        )
                    )

        if result.flags:
            result.passed = False
            logger.warning(
                "RAG context check FAILED (chunk=%d, source=%s): %d flags",
                chunk_index,
                source[:50],
                len(result.flags),
            )

        return result

    def filter_chunks(
        self,
        chunks: list[dict[str, object]],
        *,
        text_key: str = "text",
        source_key: str = "source",
    ) -> tuple[list[dict[str, object]], list[RAGCheckResult]]:
        """Filter a list of retrieved chunks, removing unsafe ones.

        Args:
            chunks: List of dicts with at least a text field.
            text_key: Key for the text content.
            source_key: Key for the source identifier.

        Returns:
            Tuple of (safe_chunks, flagged_results).
        """
        safe: list[dict[str, object]] = []
        flagged: list[RAGCheckResult] = []

        for i, chunk in enumerate(chunks):
            raw_text = chunk.get(text_key, "")
            raw_source = chunk.get(source_key, f"chunk-{i}")
            text = raw_text if isinstance(raw_text, str) else str(raw_text)
            source = raw_source if isinstance(raw_source, str) else str(raw_source)
            result = self.check_context(text, source=source, chunk_index=i)

            if result.passed:
                safe.append(chunk)
            else:
                flagged.append(result)

        if flagged:
            logger.info(
                "RAG filter: %d/%d chunks passed, %d flagged",
                len(safe),
                len(chunks),
                len(flagged),
            )

        return safe, flagged


__all__ = ["RAGContextValidator", "RAGCheckResult"]
