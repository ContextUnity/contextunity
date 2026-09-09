"""Closed lifecycle axes shared by canonical Engram contracts."""

from __future__ import annotations

from enum import Enum


class EngramMaterializationState(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"
    REJECTED = "rejected"


class EngramGovernanceState(str, Enum):
    REVIEW_REQUIRED = "review_required"
    PROVISIONAL = "provisional"
    BLOCKED = "blocked"


__all__ = ("EngramGovernanceState", "EngramMaterializationState")
