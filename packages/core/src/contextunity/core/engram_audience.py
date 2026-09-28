"""Closed, explicit recipient scopes for canonical Engrams."""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _EngramAudienceModel(BaseModel):
    """Shared hardening for the tagged Engram audience variants."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    @field_validator("tenant_id", "project_id", "user_id", check_fields=False)
    @classmethod
    def require_nonblank_identity(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Engram audience identity fields must be non-empty")
        return value


class UserEngramAudience(_EngramAudienceModel):
    """Audience visible only to one exact user."""

    kind: Literal["user"]
    tenant_id: str
    project_id: str
    user_id: str


class ProjectEngramAudience(_EngramAudienceModel):
    """Audience visible only within one exact project."""

    kind: Literal["project"]
    tenant_id: str
    project_id: str


class TenantEngramAudience(_EngramAudienceModel):
    """Audience visible only within one exact tenant."""

    kind: Literal["tenant"]
    tenant_id: str


EngramAudience: TypeAlias = Annotated[
    UserEngramAudience | ProjectEngramAudience | TenantEngramAudience,
    Field(discriminator="kind"),
]

__all__ = [
    "EngramAudience",
    "ProjectEngramAudience",
    "TenantEngramAudience",
    "UserEngramAudience",
]
