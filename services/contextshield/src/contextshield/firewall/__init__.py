"""ContextShield Firewall — prompt injection, jailbreak, and PII detection.

Multi-layered protection:
1. Deterministic pattern matching (fast, <1ms)
2. Heuristic jailbreak detection
3. PII detection (pattern + Presidio)
4. RAG context validation (poisoning detection)

Usage:
    from contextshield.firewall import Shield, ShieldResult

    shield = Shield()
    result = shield.check(user_input="...", context="...")
    if not result.allowed:
        handle_blocked(result.reason)
"""

from contextshield.firewall.shield import Shield, ShieldResult, ShieldBlockedError
from contextshield.firewall.validators import (
    InjectionValidator,
    JailbreakValidator,
    Severity,
    ValidatorResult,
)
from contextshield.firewall.pii import PIIValidator
from contextshield.firewall.rag import RAGContextValidator, RAGCheckResult

__all__ = [
    "Shield",
    "ShieldResult",
    "ShieldBlockedError",
    "InjectionValidator",
    "JailbreakValidator",
    "PIIValidator",
    "RAGContextValidator",
    "RAGCheckResult",
    "Severity",
    "ValidatorResult",
]
