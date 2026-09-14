"""Internal immutable types shared by Engram owner-evidence resolvers."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.engrams import EngramEvidenceOwnerReceipt
from contextunity.core.search_cells import SearchScope


@dataclass(frozen=True)
class ResolvedEngramOwnerEvidence:
    """One verified owner receipt plus a safe description for snapshot consumers."""

    receipt: EngramEvidenceOwnerReceipt
    snapshot_analysis: str

    @property
    def source_hash(self) -> str:
        """Expose the immutable source pin without exposing its source material."""
        return self.receipt.source_hash


@dataclass(frozen=True)
class OwnerEvidenceRead:
    """One backend-neutral lookup needed to construct an immutable owner pin."""

    table: str
    columns: str
    keys: dict[str, str]


@dataclass(frozen=True)
class OwnerEvidenceSourcePin:
    """Verified source material that becomes one owner receipt."""

    source_pin: dict[str, object]
    source_scope: SearchScope
    snapshot_analysis: str


__all__ = ("OwnerEvidenceRead", "OwnerEvidenceSourcePin", "ResolvedEngramOwnerEvidence")
