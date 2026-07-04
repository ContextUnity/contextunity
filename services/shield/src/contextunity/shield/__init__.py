"""contextunity.shield — AI Firewall and security layer for ContextUnity (Pro).

Firewall (Prompt Injection / Jailbreak / PII Detection):
    from contextunity.shield.firewall import Shield, ShieldResult, PIIValidator
    from contextunity.shield.firewall import RAGContextValidator

Signing (Ed25519 / KMS):
    from contextunity.core.ed25519 import Ed25519Backend
    from contextunity.shield.signing import KmsBackend

Policy Engine (Declarative Authorization):
    from contextunity.shield.policy import PolicyEngine, Policy, PolicyResult

Delegation Chain (Cryptographic Attenuation):
    from contextunity.shield.delegation import DelegationChain, ChainToken

Token Revocation (Instant Invalidation):
    from contextunity.shield.revocation import RevocationStore

Router Middleware (Pre-LLM Guard):
    from contextunity.shield.middleware import ShieldMiddleware, MiddlewareConfig

Audit Trail (Structured Security Events):
    from contextunity.shield.audit import AuditTrail, AuditEvent

Compliance (Enterprise Security Posture):
    from contextunity.shield.compliance import ComplianceChecker

OpenTelemetry (Security Tracing):
    from contextunity.shield.telemetry import shield_span, InstrumentedShield

gRPC TLS (Secure Channels):
    from contextunity.shield.tls import create_secure_channel, TLSConfig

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
from contextunity.shield.compliance import (
    ComplianceChecker,
    ComplianceReport,
)
from contextunity.shield.delegation import (
    AttenuationBlock,
    ChainToken,
    DelegationChain,
)
from contextunity.shield.firewall import (
    PIIValidator,
    RAGContextValidator,
    Shield,
    ShieldBlockedError,
    ShieldResult,
)
from contextunity.shield.middleware import (
    MiddlewareConfig,
    MiddlewareResult,
    ShieldMiddleware,
)
from contextunity.shield.policy import (
    ContextCondition,
    OperationCondition,
    PermissionCondition,
    Policy,
    PolicyEngine,
    PolicyResult,
    TenantCondition,
    TimeCondition,
)
from contextunity.shield.revocation import (
    RevocationStore,
)
from contextunity.shield.tls import (
    TLSConfig,
)

__all__ = [
    # Firewall
    "Shield",
    "ShieldResult",
    "ShieldBlockedError",
    "PIIValidator",
    "RAGContextValidator",
    # Policy engine
    "PolicyEngine",
    "Policy",
    "PolicyResult",
    "PermissionCondition",
    "TenantCondition",
    "OperationCondition",
    "TimeCondition",
    "ContextCondition",
    # Delegation chain
    "DelegationChain",
    "ChainToken",
    "AttenuationBlock",
    # Revocation
    "RevocationStore",
    # Audit
    "AuditTrail",
    "AuditEvent",
    "AuditEventType",
    # Middleware
    "ShieldMiddleware",
    "MiddlewareConfig",
    "MiddlewareResult",
    # Compliance
    "ComplianceChecker",
    "ComplianceReport",
    # TLS
    "TLSConfig",
]
