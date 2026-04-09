"""cu.zero Masking — PII masking gateway (business-agnostic).

Core classes:
    PIIMasker      — mask PII in text and DataFrames
    PIIUnmasker    — unmask PII tokens back to real values
    MappingStore   — encrypted storage for PII↔token mappings
    MaskingConfig  — configuration for masking rules
    EntityRule     — per-entity-type masking rule
    PostMaskScanner — validates no PII leaked through (optional)

    DEFAULT_MASKING_CONFIG — sensible defaults for Ukrainian + international PII
"""

from cu.zero.masking.config import EntityRule, MaskingConfig
from cu.zero.masking.defaults import DEFAULT_MASKING_CONFIG
from cu.zero.masking.masker import PIIMasker
from cu.zero.masking.store import MappingStore
from cu.zero.masking.unmasker import PIIUnmasker

__all__ = [
    "PIIMasker",
    "PIIUnmasker",
    "MappingStore",
    "MaskingConfig",
    "EntityRule",
    "DEFAULT_MASKING_CONFIG",
]
