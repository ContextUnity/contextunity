"""PostMaskScanner — validates no PII leaked through masking.

Use case: a doctor name "John D." might appear in a free-text column
like "Error details" that was NOT classified as a PII column.
The scanner catches these leaks.

Two detection strategies:
1. Hash-based: compare against known real values (always available)
2. Presidio-based: ML detection of PII patterns (optional, requires presidio)
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import SecurityError

from contextunity.router.cortex.privacy.masking.contracts import (
    PresidioAnalyzerLike,
    as_pandas_frame,
    load_presidio_analyzer,
)

logger = get_contextunit_logger(__name__)


@dataclass
class PIILeak:
    """A detected PII leak in masked data."""

    column: str
    row: int | str
    leak_type: str  # "known_value" | "presidio"
    value_preview: str = ""  # First 20 chars for debugging (NOT the full PII!)
    entities: list[str] = field(default_factory=list)  # Presidio entity types


class PostMaskScanner:
    """Scan masked data for residual PII.

    Args:
        known_values_hashes: Set of SHA-256 hashes of known PII values
                             (from MappingStore.get_all_real_values_hashed()).
        use_presidio: Whether to use Presidio for ML-based detection.
        presidio_language: Language for Presidio analysis.
    """

    def __init__(
        self,
        known_values_hashes: set[str] | None = None,
        use_presidio: bool = False,
        presidio_language: str = "uk",
    ) -> None:
        self._known_hashes = known_values_hashes or set()
        self._language = presidio_language
        self._presidio: PresidioAnalyzerLike | None = None

        if use_presidio:
            try:
                self._presidio = load_presidio_analyzer()
                logger.info("Presidio analyzer initialized for language: %s", presidio_language)
            except ImportError:
                logger.warning(
                    "presidio-analyzer not installed — ML-based PII detection disabled. "
                    "Install with: pip install presidio-analyzer"
                )

    @staticmethod
    def _hash(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def scan_text(self, text: str, source: str = "text") -> list[PIILeak]:
        """Scan a text string for PII leaks."""
        leaks: list[PIILeak] = []

        if not text:
            return leaks

        # Strategy 1: hash-based (known values)
        if self._known_hashes:
            # Check words and multi-word phrases
            words = text.split()
            for i, word in enumerate(words):
                if self._hash(word) in self._known_hashes:
                    leaks.append(
                        PIILeak(
                            column=source,
                            row=i,
                            leak_type="known_value",
                            value_preview=word[:20],
                        )
                    )
                # Also check bigrams (for names like "John D.")
                if i + 1 < len(words):
                    bigram = f"{word} {words[i + 1]}"
                    if self._hash(bigram) in self._known_hashes:
                        leaks.append(
                            PIILeak(
                                column=source,
                                row=i,
                                leak_type="known_value",
                                value_preview=bigram[:20],
                            )
                        )

        # Strategy 2: Presidio (if available)
        if self._presidio:
            try:
                results = self._presidio.analyze(text, language=self._language)
                for result in results:
                    leaks.append(
                        PIILeak(
                            column=source,
                            row=0,
                            leak_type="presidio",
                            entities=[result.entity_type],
                        )
                    )
            except Exception as e:
                logger.warning("Presidio analysis failed: %s", e)

        return leaks

    def scan_dataframe(self, df: object) -> list[PIILeak]:
        """Scan a masked DataFrame for residual PII.

        Checks all string columns for known PII values and Presidio detections.
        """
        frame = as_pandas_frame(df)

        leaks: list[PIILeak] = []

        for col in frame.select_dtypes(include=["object"]).columns:
            for idx, value in frame[col].items():
                if not isinstance(value, str) or not value.strip():
                    continue

                # Strategy 1: known value hash match
                if self._known_hashes and self._hash(value) in self._known_hashes:
                    leaks.append(
                        PIILeak(
                            column=col,
                            row=idx,
                            leak_type="known_value",
                            value_preview=value[:20],
                        )
                    )

                # Strategy 2: Presidio
                if self._presidio:
                    try:
                        results = self._presidio.analyze(value, language=self._language)
                        for result in results:
                            leaks.append(
                                PIILeak(
                                    column=col,
                                    row=idx,
                                    leak_type="presidio",
                                    entities=[result.entity_type],
                                )
                            )
                    except Exception:
                        pass

        return leaks


class PIILeakageError(SecurityError):
    """Raised when PII is detected in masked data.

    Inherits from contextunity.core.exceptions.SecurityError so that gRPC error
    handlers map this to PERMISSION_DENIED automatically.
    """

    code: str = "PII_LEAKAGE"

    def __init__(self, leaks: list[PIILeak]) -> None:
        self.leaks = leaks
        details = ", ".join(f"{leak.column}[{leak.row}]:{leak.leak_type}" for leak in leaks[:5])
        super().__init__(message=f"PII detected in {len(leaks)} location(s): {details}")
