"""cu.shield — AI Firewall and security layer for ContextUnity (Pro).

Firewall (Prompt Injection / Jailbreak / PII Detection):
    from cu.shield.firewall import Shield, ShieldResult, PIIValidator
    from cu.shield.firewall import RAGContextValidator

Signing (Ed25519 / KMS):
    from cu.core.ed25519 import Ed25519Backend
    from cu.shield.signing import KmsBackend

Policy Engine (Declarative Authorization):
    from cu.shield.policy import PolicyEngine, Policy, PolicyResult

Delegation Chain (Cryptographic Attenuation):
    from cu.shield.delegation import DelegationChain, ChainToken

Token Revocation (Instant Invalidation):
    from cu.shield.revocation import RevocationStore

Router Middleware (Pre-LLM Guard):
    from cu.shield.middleware import ShieldMiddleware, MiddlewareConfig

Audit Trail (Structured Security Events):
    from cu.shield.audit import AuditTrail, AuditEvent

Compliance (Enterprise Security Posture):
    from cu.shield.compliance import ComplianceChecker

OpenTelemetry (Security Tracing):
    from cu.shield.telemetry import shield_span, InstrumentedShield

gRPC TLS (Secure Channels):
    from cu.shield.tls import create_secure_channel, TLSConfig

CLI (contextctl):
    python -m cu.shield.cli project-create|project-list|project-policy|project-rotate

PII Masking (provided by cu.zero):
    from cu.zero.masking import PIIMasker, PIIUnmasker, MappingStore
"""

from cu.shield.audit import (
    AuditEvent,
    AuditEventType,
    AuditTrail,
)
from cu.shield.compliance import (
    ComplianceChecker,
    ComplianceReport,
)
from cu.shield.delegation import (
    AttenuationBlock,
    ChainToken,
    DelegationChain,
)
from cu.shield.firewall import (
    PIIValidator,
    RAGContextValidator,
    Shield,
    ShieldBlockedError,
    ShieldResult,
)
from cu.shield.middleware import (
    MiddlewareConfig,
    MiddlewareResult,
    ShieldMiddleware,
)
from cu.shield.policy import (
    ContextCondition,
    OperationCondition,
    PermissionCondition,
    Policy,
    PolicyEngine,
    PolicyResult,
    TenantCondition,
    TimeCondition,
)
from cu.shield.revocation import (
    RevocationStore,
)
from cu.shield.tls import (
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
