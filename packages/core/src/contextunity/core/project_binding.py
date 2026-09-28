"""Closed signed project/platform bindings for ContextTokens."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias


@dataclass(frozen=True, slots=True)
class ProjectBound:
    """Signed authority bound to one exact manifest project id."""

    project_id: str

    def __post_init__(self) -> None:
        project_id = self.project_id.strip()
        if not project_id:
            raise ValueError("ProjectBound requires a non-empty project_id")
        if ":" in project_id:
            raise ValueError("ProjectBound project_id must not contain the kid delimiter ':'")
        object.__setattr__(self, "project_id", project_id)


@dataclass(frozen=True, slots=True)
class PlatformBound:
    """Explicit signed platform authority; never inferred from a null project."""


ProjectBinding: TypeAlias = ProjectBound | PlatformBound

__all__ = ["PlatformBound", "ProjectBinding", "ProjectBound"]
