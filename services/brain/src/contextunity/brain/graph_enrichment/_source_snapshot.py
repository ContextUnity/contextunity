"""Canonical content-safe snapshots for immutable source revisions."""

from __future__ import annotations

from hashlib import sha256
from typing import Literal, Self
from uuid import UUID

from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import ScopePath
from pydantic import ConfigDict, Field, model_validator

from ._canonical import canonical_json_bytes
from ._models import GRAPH_ENRICHMENT_MAX_NODES, SourceVisibility


class _SourceSnapshotModel(StrictPayloadModel):
    """Private immutable source-snapshot base with a closed input schema."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class SnapshotMember(_SourceSnapshotModel):
    """One exact lifecycle manifest member in persisted ordinal order."""

    ordinal: int = Field(ge=0)
    record_key: str = Field(min_length=1, max_length=65_536)
    content: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    manifest_cell_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=4_096)
    reference_label: str | None = Field(default=None, min_length=1, max_length=4_096)
    reference_locator: str | None = Field(default=None, min_length=1, max_length=8_192)
    reference_anchor: str | None = Field(default=None, min_length=1, max_length=4_096)
    scope_path: ScopePath
    source_visibility: SourceVisibility

    @model_validator(mode="after")
    def validate_integrity(self) -> Self:
        if sha256(self.content.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("snapshot member content_hash must match UTF-8 content")
        if self.reference_anchor is not None and (
            self.reference_locator is None or self.reference_anchor.startswith("#")
        ):
            raise ValueError("snapshot member reference_anchor requires a locator without '#'")
        return self


class ImmutableSourceRevisionSnapshot(_SourceSnapshotModel):
    """Locked source revision and its canonical content-safe manifest projection."""

    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    source_owner_user_id: str | None = Field(default=None, min_length=1, max_length=128)
    source_visibility: SourceVisibility
    redaction_status: Literal["not_redacted", "redacted"] = "not_redacted"
    scope_path: ScopePath
    manifest_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    members: tuple[SnapshotMember, ...] = Field(min_length=1, max_length=GRAPH_ENRICHMENT_MAX_NODES)

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.model_dump(mode="json"))

    def snapshot_digest(self) -> str:
        return sha256(self.canonical_bytes()).hexdigest()

    @model_validator(mode="after")
    def validate_members(self) -> Self:
        if self.source_visibility == "user" and self.source_owner_user_id is None:
            raise ValueError("user-visible snapshots require a source owner")
        if tuple(member.ordinal for member in self.members) != tuple(range(len(self.members))):
            raise ValueError("snapshot member ordinals must be contiguous and ordered")
        if len({member.record_key for member in self.members}) != len(self.members):
            raise ValueError("snapshot member record_key values must be unique")
        if any(
            member.scope_path != self.scope_path
            or member.source_visibility != self.source_visibility
            for member in self.members
        ):
            raise ValueError("snapshot members must match source scope and visibility")
        return self


__all__ = ("ImmutableSourceRevisionSnapshot", "SnapshotMember")
