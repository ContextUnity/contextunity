"""ContextShield — AI Firewall and security layer for ContextUnity (Pro).

Firewall (Prompt Injection / Jailbreak / PII Detection):
    from contextshield.firewall import Shield, ShieldResult, PIIValidator
    from contextshield.firewall import RAGContextValidator

Signing (Ed25519 / KMS):
    from contextcore.ed25519 import Ed25519Backend
    from contextshield.signing import KmsBackend

Policy Engine (Declarative Authorization):
    from contextshield.policy import PolicyEngine, Policy, PolicyResult

Delegation Chain (Cryptographic Attenuation):
    from contextshield.delegation import DelegationChain, ChainToken

Token Revocation (Instant Invalidation):
    from contextshield.revocation import RevocationStore

Router Middleware (Pre-LLM Guard):
    from contextshield.middleware import ShieldMiddleware, MiddlewareConfig

Audit Trail (Structured Security Events):
    from contextshield.audit import AuditTrail, AuditEvent

Compliance (Enterprise Security Posture):
    from contextshield.compliance import ComplianceChecker

OpenTelemetry (Security Tracing):
    from contextshield.telemetry import shield_span, InstrumentedShield

gRPC TLS (Secure Channels):
    from contextshield.tls import create_secure_channel, TLSConfig

CLI (contextctl):
    python -m contextshield.cli project-create|project-list|project-policy|project-rotate

PII Masking (provided by ContextZero):
    from contextzero.masking import PIIMasker, PIIUnmasker, MappingStore
"""

from contextshield.audit import (
    AuditEvent,
    AuditEventType,
    AuditTrail,
)
from contextshield.compliance import (
    ComplianceChecker,
    ComplianceReport,
)
from contextshield.delegation import (
    AttenuationBlock,
    ChainToken,
    DelegationChain,
)
from contextshield.firewall import (
    PIIValidator,
    RAGContextValidator,
    Shield,
    ShieldBlockedError,
    ShieldResult,
)
from contextshield.middleware import (
    MiddlewareConfig,
    MiddlewareResult,
    ShieldMiddleware,
)
from contextshield.policy import (
    ContextCondition,
    OperationCondition,
    PermissionCondition,
    Policy,
    PolicyEngine,
    PolicyResult,
    TenantCondition,
    TimeCondition,
)
from contextshield.revocation import (
    RevocationStore,
)
from contextshield.tls import (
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
