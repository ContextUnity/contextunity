"""Canonical typed ownership for durable Engram records and commits."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from contextunity.core.engram_audience import (
    ProjectEngramAudience,
    TenantEngramAudience,
    UserEngramAudience,
)
from contextunity.core.engram_operations import EngramServiceSelection

EngramOwnerKind = Literal["user", "project", "tenant"]
EngramAudience = UserEngramAudience | ProjectEngramAudience | TenantEngramAudience


@dataclass(frozen=True, slots=True)
class EngramOwner:
    """One exact canonical owner; `project_id` is publisher context for tenant owners."""

    tenant_id: str
    kind: EngramOwnerKind
    id: str
    project_id: str

    def __post_init__(self) -> None:
        if any(not value.strip() for value in (self.tenant_id, self.id, self.project_id)):
            raise ValueError("Engram owner identities must be non-empty")
        if self.kind not in {"user", "project", "tenant"}:
            raise ValueError("Engram owner kind is unsupported")
        if self.kind == "project" and self.id != self.project_id:
            raise ValueError("Project Engram owner id must match its project")
        if self.kind == "tenant" and self.id != self.tenant_id:
            raise ValueError("Tenant Engram owner id must match its tenant")

    @property
    def owner_user_id(self) -> str | None:
        """Return the legacy user column value only for user-owned records."""
        return self.id if self.kind == "user" else None

    @classmethod
    def from_audience(
        cls,
        audience: EngramAudience,
        *,
        producer_project_id: str,
    ) -> EngramOwner:
        """Map a closed service audience to the exact canonical owner key."""
        if not producer_project_id.strip():
            raise ValueError("Engram producer project identity must be non-empty")
        if isinstance(audience, UserEngramAudience):
            if audience.project_id != producer_project_id:
                raise ValueError("User Engram owner must match the producer project")
            return cls(
                tenant_id=audience.tenant_id,
                kind="user",
                id=audience.user_id,
                project_id=audience.project_id,
            )
        if isinstance(audience, ProjectEngramAudience):
            if audience.project_id != producer_project_id:
                raise ValueError("Project Engram owner must match the producer project")
            return cls(
                tenant_id=audience.tenant_id,
                kind="project",
                id=audience.project_id,
                project_id=producer_project_id,
            )
        return cls(
            tenant_id=audience.tenant_id,
            kind="tenant",
            id=audience.tenant_id,
            project_id=producer_project_id,
        )


@dataclass(frozen=True, slots=True)
class EngramOperationCommit:
    """Expected running operation identity to commit with its canonical Engram."""

    operation_id: UUID
    input_digest_version: Literal[2]
    input_digest: str
    selection: EngramServiceSelection

    def __post_init__(self) -> None:
        if self.input_digest_version != 2:
            raise ValueError("Engram operation input digest version must be 2")
        if len(self.input_digest) != 64 or any(
            character not in "0123456789abcdef" for character in self.input_digest
        ):
            raise ValueError("Engram operation input digest must be lowercase SHA-256")

    def validate_owner(self, owner: EngramOwner) -> None:
        """Require the immutable source selection to belong to this owner key."""
        audience = self.selection.audience
        audience_owner_id = (
            audience.project_id
            if isinstance(audience, (UserEngramAudience, ProjectEngramAudience))
            else audience.tenant_id
        )
        if (
            audience.kind != owner.kind
            or audience.tenant_id != owner.tenant_id
            or audience_owner_id != owner.id
        ):
            raise ValueError("Engram operation selection does not match its canonical owner")


__all__ = (
    "EngramAudience",
    "EngramOperationCommit",
    "EngramOwner",
    "EngramOwnerKind",
)
