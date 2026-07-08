"""PII and policy gates for auto-extracted BrainCell candidates."""

from __future__ import annotations

import re
from dataclasses import dataclass

_PII_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PII_PHONE = re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")
_PII_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


@dataclass(frozen=True)
class PolicyVerdict:
    allowed: bool
    reason: str | None = None


def contains_pii(text: str) -> bool:
    """Return True when obvious PII patterns are present in candidate content."""
    if _PII_EMAIL.search(text):
        return True
    if _PII_PHONE.search(text):
        return True
    return bool(_PII_SSN.search(text))


def policy_filter_candidate(
    *,
    content: str,
    tenant_id: str,
    source_tenant_id: str | None = None,
) -> PolicyVerdict:
    """Apply durable-write policy before upserting an auto-extracted BrainCell."""
    if source_tenant_id is not None and source_tenant_id != tenant_id:
        return PolicyVerdict(allowed=False, reason="tenant_mismatch")
    if contains_pii(content):
        return PolicyVerdict(allowed=False, reason="pii_detected")
    stripped = content.strip()
    if not stripped:
        return PolicyVerdict(allowed=False, reason="empty_content")
    return PolicyVerdict(allowed=True)


__all__ = ["PolicyVerdict", "contains_pii", "policy_filter_candidate"]
