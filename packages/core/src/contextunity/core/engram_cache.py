"""Canonical cache identity for immutable, source-bound Engram revisions."""

from __future__ import annotations

import hashlib
from typing import Literal

from .cell_source import CellSourceVisibility
from .search_cells import CellVisibility, SearchScope

type EngramRedactionStatus = Literal["not_redacted"]
type EngramReviewerState = Literal["not_required", "pending"]
type EngramSourceType = Literal["manual", "router_consolidation"]
type EngramCacheStability = Literal["source_bound"]


def engram_cache_key(
    *,
    content_hash: str,
    source_hash: str,
    scope: SearchScope,
    visibility: CellVisibility,
    source_visibility: CellSourceVisibility,
    redaction_status: EngramRedactionStatus,
    source_type: EngramSourceType,
    reviewer_state: EngramReviewerState,
) -> str:
    """Return the canonical cache identity for one exact persisted record."""
    identity = "|".join(
        (
            content_hash,
            source_hash,
            scope.mode,
            scope.path or "",
            str(scope.max_depth or ""),
            visibility,
            source_visibility,
            redaction_status,
            source_type,
            reviewer_state,
        )
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


__all__ = (
    "EngramCacheStability",
    "EngramRedactionStatus",
    "EngramReviewerState",
    "EngramSourceType",
    "engram_cache_key",
)
