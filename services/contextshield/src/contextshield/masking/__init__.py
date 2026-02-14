"""Re-export masking from contextzero.

All masking functionality lives in contextzero.masking.
This module provides backward-compatible imports.

    from contextshield.masking import PIIMasker  # works
    from contextzero.masking import PIIMasker     # preferred
"""

from contextzero.masking.config import EntityRule, MaskingConfig
from contextzero.masking.encryption import (
    EncryptionBackend,
    FernetBackend,
    PlaintextBackend,
)
from contextzero.masking.masker import PIIMasker
from contextzero.masking.store import TOKEN_PATTERN, MappingStore
from contextzero.masking.tokens import TokenGenerator
from contextzero.masking.unmasker import PIIUnmasker

__all__ = [
    "PIIMasker",
    "PIIUnmasker",
    "MappingStore",
    "MaskingConfig",
    "EntityRule",
    "EncryptionBackend",
    "FernetBackend",
    "PlaintextBackend",
    "TokenGenerator",
    "TOKEN_PATTERN",
]
