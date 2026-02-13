"""ContextShield Masking — DEPRECATED. Use contextzero.masking instead.

This module re-exports from contextzero.masking for backward compatibility.
All masking functionality has been moved to the ContextZero package.

Migration:
    # Before (deprecated)
    from contextshield.masking import PIIMasker, PIIUnmasker, MappingStore

    # After (recommended)
    from contextzero.masking import PIIMasker, PIIUnmasker, MappingStore
"""

import warnings

warnings.warn(
    "contextshield.masking is deprecated — use contextzero.masking instead. "
    "This re-export will be removed in contextshield 0.4.0.",
    DeprecationWarning,
    stacklevel=2,
)

from contextzero.masking.config import EntityRule, MaskingConfig  # noqa: E402
from contextzero.masking.masker import PIIMasker  # noqa: E402
from contextzero.masking.store import MappingStore  # noqa: E402
from contextzero.masking.unmasker import PIIUnmasker  # noqa: E402

__all__ = [
    "PIIMasker",
    "PIIUnmasker",
    "MappingStore",
    "MaskingConfig",
    "EntityRule",
]
