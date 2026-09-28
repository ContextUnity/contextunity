"""Shared policy version for canonical Brain Engram curation."""

from __future__ import annotations

from typing import Final, Literal, TypeAlias

EngramCurationPolicyVersion: TypeAlias = Literal["contextunity.engram-curation/v1"]
ENGRAM_CURATION_POLICY_VERSION: Final[EngramCurationPolicyVersion] = "contextunity.engram-curation/v1"

__all__ = ["ENGRAM_CURATION_POLICY_VERSION", "EngramCurationPolicyVersion"]
