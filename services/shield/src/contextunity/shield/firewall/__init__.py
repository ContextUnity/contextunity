"""contextunity.shield Firewall — prompt injection, jailbreak, and PII detection.

Multi-layered protection:
1. Deterministic pattern matching (fast, <1ms)
2. Heuristic jailbreak detection
3. PII detection (pattern + Presidio)
4. RAG context validation (poisoning detection)

Usage:
    from contextunity.shield.firewall import Shield, ShieldResult

    shield = Shield()
    result = shield.check(user_input="...", context="...")
    if not result.allowed:
        handle_blocked(result.reason)
"""

from contextunity.shield.firewall.pii import PIIValidator
from contextunity.shield.firewall.rag import RAGCheckResult, RAGContextValidator
from contextunity.shield.firewall.shield import Shield, ShieldBlockedError, ShieldResult
from contextunity.shield.firewall.validators import (
    InjectionValidator,
    JailbreakValidator,
    Severity,
    ValidatorResult,
)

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
