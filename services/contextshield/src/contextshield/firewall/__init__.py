"""ContextShield Firewall — prompt injection and jailbreak detection.

Multi-layered protection:
1. Deterministic pattern matching (fast, <1ms)
2. Heuristic jailbreak detection
3. Optional ML-based classifier (future)

Usage:
    from contextshield.firewall import Shield, ShieldResult

    shield = Shield()
    result = shield.check(user_input="...", context="...")
    if not result.allowed:
        handle_blocked(result.reason)
"""

from contextshield.firewall.shield import Shield, ShieldResult
from contextshield.firewall.validators import (
    InjectionValidator,
    JailbreakValidator,
    ValidatorResult,
)

__all__ = [
    "Shield",
    "ShieldResult",
    "InjectionValidator",
    "JailbreakValidator",
    "ValidatorResult",
]
