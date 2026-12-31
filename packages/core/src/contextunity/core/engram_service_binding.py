"""Closed Router-only service authority for Engram consolidation."""

from __future__ import annotations

import math
import time
from typing import Literal, Self, TypeGuard

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .engram_audience import (
    EngramAudience,
    ProjectEngramAudience,
    UserEngramAudience,
)
from .project_binding import ProjectBinding, ProjectBound
from .token_utils.identity import TokenKind, is_canonical_token_id


def is_finite_timestamp(value: object) -> TypeGuard[int | float]:
    """Return whether ``value`` is a finite non-bool int or float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


class EngramServiceBinding(BaseModel):
    """Signed graph-purpose binding carried by a ContextToken."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    issuer: Literal["contextunity.router"]
    service_id: Literal["contextunity.router"]
    purpose: Literal["engram_consolidation"]
    tenant_id: str
    producer_project_id: str
    audience: EngramAudience

    @field_validator("tenant_id", "producer_project_id")
    @classmethod
    def require_nonblank_identity(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Engram service binding identities must be non-empty")
        return value

    @model_validator(mode="after")
    def validate_audience_scope(self) -> Self:
        if self.audience.tenant_id != self.tenant_id:
            raise ValueError("Engram service binding tenant must match its audience")
        if (
            isinstance(self.audience, (UserEngramAudience, ProjectEngramAudience))
            and self.audience.project_id != self.producer_project_id
        ):
            raise ValueError("User and project audiences must match the producer project")
        return self

    def validate_token_claims(
        self,
        *,
        token_id: str,
        project_binding: ProjectBinding | None,
        allowed_tenants: tuple[str, ...],
        permissions: tuple[str, ...],
        effective_permissions: frozenset[str],
        exp_unix: float | None,
        iat: float | None,
        user_id: str | None,
        agent_id: str | None,
        token_kind: TokenKind | None = None,
    ) -> None:
        """Require the enclosing token to carry only this short-lived graph authority."""
        if not is_finite_timestamp(iat) or not is_finite_timestamp(exp_unix):
            raise ValueError("Engram service token requires finite numeric timestamps")
        now = time.time()
        duration = exp_unix - iat
        if (
            user_id is not None
            or agent_id is not None
            or not isinstance(project_binding, ProjectBound)
            or project_binding.project_id != self.producer_project_id
            or allowed_tenants != (self.tenant_id,)
            or permissions != ("brain:engram:consolidate",)
            or effective_permissions != frozenset({"brain:engram:consolidate"})
            or not is_finite_timestamp(duration)
            or duration <= 0
            or duration > 300
            or iat > now + 30
            or exp_unix <= now
        ):
            raise ValueError("Engram service token binding violates its closed authority")
        if not is_canonical_token_id(token_id):
            raise ValueError("Engram service token id must be a canonical lowercase UUIDv4")
        if token_kind not in (None, TokenKind.SERVICE):
            raise ValueError("Engram service token binding requires a service token")


__all__ = ["EngramServiceBinding", "is_finite_timestamp"]
