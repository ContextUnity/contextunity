"""PII and policy gates for auto-extracted BrainCell candidates."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core import pii as pii_policy


@dataclass(frozen=True)
class PolicyVerdict:
    allowed: bool
    reason: str | None = None


def policy_filter_candidate(
    *,
    content: str,
    tenant_id: str,
    source_tenant_id: str | None = None,
) -> PolicyVerdict:
    """Apply durable-write policy before upserting an auto-extracted BrainCell."""
    if source_tenant_id is not None and source_tenant_id != tenant_id:
        return PolicyVerdict(allowed=False, reason="tenant_mismatch")
    if pii_policy.contains_pii(content):
        return PolicyVerdict(allowed=False, reason="pii_detected")
    stripped = content.strip()
    if not stripped:
        return PolicyVerdict(allowed=False, reason="empty_content")
    return PolicyVerdict(allowed=True)


__all__ = ["PolicyVerdict", "policy_filter_candidate"]
