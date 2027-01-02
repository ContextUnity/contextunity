"""contextunity.shield — AI Firewall and security layer for ContextUnity (Pro).

Firewall (Prompt Injection / Jailbreak / PII Detection):
    from contextunity.shield.firewall import Shield, ShieldResult, PIIValidator
    from contextunity.shield.firewall import RAGContextValidator

Signing (Ed25519 / KMS):
    from contextunity.core.ed25519 import Ed25519Backend
    from contextunity.shield.signing import KmsBackend

Token Revocation (Instant Invalidation):
    from contextunity.shield.revocation import RevocationStore

Audit Trail (Structured Security Events):
    from contextunity.shield.audit import AuditTrail, AuditEvent

CLI (contextctl):
    python -m contextunity.shield.cli project-create|project-list|project-policy|project-rotate

PII Masking (provided by contextunity.router):
    from contextunity.router.cortex.shadower.masking import Anonymizer, MappingStore
"""

from contextunity.shield.audit import (
    AuditEvent,
    AuditEventType,
    AuditTrail,
)
from contextunity.shield.firewall import (
    PIIValidator,
    RAGContextValidator,
    Shield,
    ShieldBlockedError,
    ShieldResult,
)
from contextunity.shield.revocation import (
    RevocationStore,
)

__all__ = [
    # Firewall
    "Shield",
    "ShieldResult",
    "ShieldBlockedError",
    "PIIValidator",
    "RAGContextValidator",
    # Revocation
    "RevocationStore",
    # Audit
    "AuditTrail",
    "AuditEvent",
    "AuditEventType",
]
