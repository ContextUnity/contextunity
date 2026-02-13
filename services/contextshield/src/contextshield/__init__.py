"""ContextShield — AI Firewall and PII masking for ContextUnity.

PII Masking (Sandwich Architecture):
    from contextshield.masking import PIIMasker, PIIUnmasker, MappingStore
    from contextshield.masking import MaskingConfig, EntityRule

Firewall (Prompt Injection / Jailbreak Detection):
    from contextshield.firewall import Shield, ShieldResult
"""

from contextshield.masking import (
    PIIMasker,
    PIIUnmasker,
    MappingStore,
    MaskingConfig,
    EntityRule,
)
from contextshield.firewall import (
    Shield,
    ShieldResult,
)

__all__ = [
    # Masking
    "PIIMasker",
    "PIIUnmasker",
    "MappingStore",
    "MaskingConfig",
    "EntityRule",
    # Firewall
    "Shield",
    "ShieldResult",
]
