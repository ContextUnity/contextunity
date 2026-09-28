"""Strict source authority and selection contracts for Router consolidation."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, FiniteFloat, StrictBool, StrictInt, StrictStr, field_validator, model_validator

from .cell_edges import CellEdgeRevisionRef, CellRelation
from .engram_audience import EngramAudience, ProjectEngramAudience, TenantEngramAudience, UserEngramAudience
from .engram_provenance import (
    EngramEvidenceOwnerReceipt,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    engram_evidence_identity,
    requires_engram_owner_receipt,
)
from .parsing import json_dumps
from .sdk.types import StrictPayloadModel
from .types import ContextUnitPayload, is_json_dict, is_json_value

MAX_ENGRAM_SOURCE_REFS = 64
_MAX_STRUCT_SAFE_REVISION = (1 << 53) - 1
_SHA256 = re.compile(r"(?:sha256:)?[0-9a-f]{64}\Z")
_UTC_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\Z")
SourceGrantAudienceKind = Literal["project", "tenant"]
EngramSourceKind = Literal["cell_source", "cell_edge_revision"]
SourceGrantState = Literal["active", "revoked"]
SourceEndpointRole = Literal["source", "target"]


class _EngramSourceModel(StrictPayloadModel):
    """Closed immutable payload model shared by source authority contracts."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


def _concrete_identity(value: str, label: str) -> str:
    if not value.strip() or value == "*":
        raise ValueError(f"{label} must be a concrete identity")
    return value


def _canonical_uuid(value: str, label: str) -> str:
    try:
        canonical = str(UUID(value))
    except ValueError as exc:
        raise ValueError(f"{label} must be a canonical UUID") from exc
    if canonical != value:
        raise ValueError(f"{label} must be a lowercase canonical UUID")
    return value


def _utc_timestamp(value: object) -> datetime:
    if isinstance(value, str):
        if _UTC_ISO.fullmatch(value) is None:
            raise ValueError("timestamps must use RFC 3339 UTC with a Z suffix")
        value = datetime.fromisoformat(value[:-1] + "+00:00")
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware UTC values")
    if value.utcoffset() != timedelta(0):
        raise ValueError("timestamps must use UTC")
    return value.astimezone(timezone.utc)


class SetTenantEngramAuthorityInput(_EngramSourceModel):
    """CAS update that binds one ProjectBound publisher to an exact tenant."""

    tenant_id: StrictStr = Field(min_length=1)
    publisher_project_id: StrictStr = Field(min_length=1)
    expected_revision: StrictInt = Field(ge=0)

    @field_validator("tenant_id", "publisher_project_id")
    @classmethod
    def validate_concrete_identity(cls, value: str) -> str:
        return _concrete_identity(value, "authority identity")


class _SourceGrantInput(_EngramSourceModel):
    """Shared closed exact-scope fields for grant and revoke CAS requests."""

    tenant_id: StrictStr = Field(min_length=1)
    audience_kind: SourceGrantAudienceKind
    audience_id: StrictStr = Field(min_length=1)
    source_kind: EngramSourceKind
    source_id: StrictStr = Field(min_length=1)
    source_revision_id: StrictStr = Field(min_length=1)
    expected_revision: StrictInt = Field(ge=0)

    @field_validator("tenant_id", "audience_id", "source_id", "source_revision_id")
    @classmethod
    def validate_concrete_identity(cls, value: str) -> str:
        return _concrete_identity(value, "source grant identity")

    @model_validator(mode="after")
    def validate_exact_scope(self) -> Self:
        if self.audience_kind == "tenant" and self.audience_id != self.tenant_id:
            raise ValueError("tenant source grants must name their exact tenant")
        _canonical_uuid(self.source_id, "source id")
        _canonical_uuid(self.source_revision_id, "source revision id")
        return self


class GrantEngramSourceInput(_SourceGrantInput):
    """Create or reactivate one Brain-pinned source grant using compare-and-swap."""


class RevokeEngramSourceGrantInput(_SourceGrantInput):
    """Revoke one exact immutable source grant revision using compare-and-swap."""


class SelectEngramSourcesRequest(_EngramSourceModel):
    """Bounded explicit-audience source selection over a half-open UTC window."""

    audience: EngramAudience
    accepted_at_start: datetime
    accepted_at_end: datetime
    max_source_refs: StrictInt = Field(ge=1, le=MAX_ENGRAM_SOURCE_REFS)

    @field_validator("accepted_at_start", "accepted_at_end", mode="before")
    @classmethod
    def validate_utc_window_boundary(cls, value: object) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if self.audience.kind not in ("project", "tenant"):
            raise ValueError("source selection requires a Project or Tenant audience")
        if self.accepted_at_start >= self.accepted_at_end:
            raise ValueError("accepted_at window must be non-empty and half-open")
        return self


class EngramSourcePinReceipt(_EngramSourceModel):
    """One exact CellSource pin, optionally naming a CellEdge endpoint role."""

    endpoint_role: SourceEndpointRole | None = None
    source_id: StrictStr = Field(min_length=1)
    source_revision_id: StrictStr = Field(min_length=1)
    record_key: StrictStr = Field(min_length=1)
    cell_id: StrictStr = Field(min_length=1)
    content_hash: StrictStr = Field(pattern=r"^(?:sha256:)?[0-9a-f]{64}$")
    manifest_hash: StrictStr = Field(pattern=r"^(?:sha256:)?[0-9a-f]{64}$")

    @field_validator("source_id", "source_revision_id", "cell_id")
    @classmethod
    def validate_canonical_uuid(cls, value: str) -> str:
        return _canonical_uuid(value, "source pin identity")

    @field_validator("record_key")
    @classmethod
    def validate_record_key(cls, value: str) -> str:
        return _concrete_identity(value, "source record key")


class EngramSelectedCell(_EngramSourceModel):
    """One bounded tenant-visible cell projection pinned to a current source grant."""

    source_id: StrictStr = Field(min_length=1)
    source_revision_id: StrictStr = Field(min_length=1)
    accepted_at: datetime
    manifest_hash: StrictStr = Field(pattern=r"^(?:sha256:)?[0-9a-f]{64}$")
    grant_id: StrictStr = Field(min_length=1)
    grant_revision: StrictInt = Field(ge=1, le=_MAX_STRUCT_SAFE_REVISION)
    tenant_authority_revision: StrictInt | None = Field(default=None, ge=1, le=_MAX_STRUCT_SAFE_REVISION)
    cell_id: StrictStr = Field(min_length=1)
    record_key: StrictStr = Field(min_length=1)
    content: StrictStr
    content_hash: StrictStr = Field(pattern=r"^(?:sha256:)?[0-9a-f]{64}$")

    @field_validator("accepted_at", mode="before")
    @classmethod
    def validate_accepted_at(cls, value: object) -> datetime:
        return _utc_timestamp(value)

    @field_validator("source_id", "source_revision_id", "grant_id", "cell_id")
    @classmethod
    def validate_canonical_uuid(cls, value: str) -> str:
        return _canonical_uuid(value, "source selection identity")

    @field_validator("record_key")
    @classmethod
    def validate_record_key(cls, value: str) -> str:
        return _concrete_identity(value, "source record key")


class EngramSelectedEdge(_EngramSourceModel):
    """One narrow current CellEdge projection and its two immutable endpoint pins."""

    edge_id: StrictStr = Field(min_length=1)
    revision_id: StrictStr = Field(min_length=1)
    created_at: datetime
    content_hash: StrictStr = Field(pattern=r"^(?:sha256:)?[0-9a-f]{64}$")
    source_cell_id: StrictStr = Field(min_length=1)
    target_cell_id: StrictStr = Field(min_length=1)
    relation: CellRelation
    weight: float = Field(ge=0.0, le=1.0)
    grant_id: StrictStr = Field(min_length=1)
    grant_revision: StrictInt = Field(ge=1, le=_MAX_STRUCT_SAFE_REVISION)
    tenant_authority_revision: StrictInt | None = Field(default=None, ge=1, le=_MAX_STRUCT_SAFE_REVISION)
    endpoint_pins: tuple[EngramSourcePinReceipt, EngramSourcePinReceipt]

    @field_validator("relation", mode="before")
    @classmethod
    def validate_relation(cls, value: object) -> CellRelation:
        try:
            return CellRelation(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("unknown CellEdge relation") from exc

    @field_validator("created_at", mode="before")
    @classmethod
    def validate_created_at(cls, value: object) -> datetime:
        return _utc_timestamp(value)

    @field_validator("edge_id", "revision_id", "grant_id", "source_cell_id", "target_cell_id")
    @classmethod
    def validate_canonical_uuid(cls, value: str) -> str:
        return _canonical_uuid(value, "edge selection identity")

    @model_validator(mode="after")
    def validate_endpoint_pins(self) -> Self:
        source_pin, target_pin = self.endpoint_pins
        if (
            source_pin.endpoint_role != "source"
            or target_pin.endpoint_role != "target"
            or source_pin.cell_id != self.source_cell_id
            or target_pin.cell_id != self.target_cell_id
        ):
            raise ValueError("CellEdge selection requires exact source and target pins")
        return self


class TenantEngramAuthorityReceipt(_EngramSourceModel):
    """Current CAS revision for one tenant's explicit Engram publisher."""

    tenant_id: StrictStr = Field(min_length=1)
    publisher_project_id: StrictStr = Field(min_length=1)
    revision: StrictInt = Field(ge=1)
    state: SourceGrantState
    updated_by_user_id: StrictStr = Field(min_length=1)
    updated_by_project_id: StrictStr = Field(min_length=1)
    updated_at: StrictStr = Field(min_length=1)


class EngramSourceGrantReceipt(_EngramSourceModel):
    """CAS receipt for one immutable source-to-audience grant."""

    tenant_id: StrictStr = Field(min_length=1)
    audience_kind: SourceGrantAudienceKind
    audience_id: StrictStr = Field(min_length=1)
    source_kind: EngramSourceKind
    source_id: StrictStr = Field(min_length=1)
    source_revision_id: StrictStr = Field(min_length=1)
    source_hash: StrictStr = Field(pattern=r"^(?:sha256:)?[0-9a-f]{64}$")
    grant_id: StrictStr = Field(min_length=1)
    current_revision: StrictInt = Field(ge=1)
    state: SourceGrantState
    tenant_authority_revision: StrictInt | None = Field(default=None, ge=1)
    source_pins: tuple[EngramSourcePinReceipt, ...] = Field(min_length=1)
    updated_by_user_id: StrictStr = Field(min_length=1)
    updated_by_project_id: StrictStr = Field(min_length=1)
    updated_at: StrictStr = Field(min_length=1)


class SelectEngramSourcesReceipt(_EngramSourceModel):
    """Immutable bounded source and edge projection returned by Brain selection."""

    audience: EngramAudience
    accepted_at_start: datetime
    accepted_at_end: datetime
    tenant_authority_revision: StrictInt | None = Field(default=None, ge=1, le=_MAX_STRUCT_SAFE_REVISION)
    cells: tuple[EngramSelectedCell, ...] = ()
    edges: tuple[EngramSelectedEdge, ...] = ()

    @field_validator("accepted_at_start", "accepted_at_end", mode="before")
    @classmethod
    def validate_utc_window_boundary(cls, value: object) -> datetime:
        return _utc_timestamp(value)

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        tenant_audience = isinstance(self.audience, TenantEngramAudience)
        if self.audience.kind == "user":
            raise ValueError("User service selection receipt is not admitted by this contract")
        if self.accepted_at_start >= self.accepted_at_end:
            raise ValueError("selection receipt window must be non-empty and half-open")
        if tenant_audience != (self.tenant_authority_revision is not None):
            raise ValueError("tenant selection requires exactly one authority revision")
        if any(not self.accepted_at_start <= cell.accepted_at < self.accepted_at_end for cell in self.cells):
            raise ValueError("selected CellSource accepted_at is outside the requested window")
        cell_ids = {cell.cell_id for cell in self.cells}
        if len(cell_ids) != len(self.cells):
            raise ValueError("selected Cell IDs must be unique")
        edge_ids = {edge.edge_id for edge in self.edges}
        if len(edge_ids) != len(self.edges):
            raise ValueError("selected CellEdge IDs must be unique")
        if any(edge.source_cell_id not in cell_ids or edge.target_cell_id not in cell_ids for edge in self.edges):
            raise ValueError("selected CellEdge endpoints must be selected current Cells")
        cell_by_id = {cell.cell_id: cell for cell in self.cells}
        for edge in self.edges:
            for pin in edge.endpoint_pins:
                cell = cell_by_id[pin.cell_id]
                if (
                    pin.source_id != cell.source_id
                    or pin.source_revision_id != cell.source_revision_id
                    or pin.record_key != cell.record_key
                    or pin.content_hash != cell.content_hash
                    or pin.manifest_hash != cell.manifest_hash
                ):
                    raise ValueError("CellEdge endpoint pins must match selected current Cells")
        revisions = (
            *[cell.tenant_authority_revision for cell in self.cells],
            *[edge.tenant_authority_revision for edge in self.edges],
        )
        if any(revision != self.tenant_authority_revision for revision in revisions):
            raise ValueError("selection grants must pin the current tenant authority revision")
        return self


def encode_select_engram_sources_request(request: SelectEngramSourcesRequest) -> ContextUnitPayload:
    """Encode one validated bounded source-selection request for the Brain wire."""
    if request.audience.kind not in ("project", "tenant"):
        raise ValueError("source selection requires a Project or Tenant audience")
    return request.model_dump(mode="json")


def _normalize_source_grant_struct_payload(payload: object) -> object:
    """Restore the closed grant and authority revision fields from protobuf Struct."""
    if not is_json_dict(payload):
        return payload
    normalized = dict(payload)
    for field_name in ("expected_revision", "current_revision", "revision", "tenant_authority_revision"):
        value = normalized.get(field_name)
        if isinstance(value, float):
            if not math.isfinite(value) or not value.is_integer():
                raise ValueError(f"{field_name} must be an exact finite integer")
            normalized[field_name] = int(value)
    return normalized


def _decode_source_grant_model(payload: object, model: type[_EngramSourceModel]) -> _EngramSourceModel:
    """Decode one strict finite JSON source-grant payload."""
    normalized = _normalize_source_grant_struct_payload(payload)
    if not is_json_dict(normalized):
        raise ValueError("source grant payload must be a finite JSON object")
    return model.model_validate_json(json_dumps(normalized, ensure_ascii=False))


def encode_grant_engram_source_input(request: GrantEngramSourceInput) -> ContextUnitPayload:
    """Encode one source-grant compare-and-swap request for Brain."""
    return request.model_dump(mode="json")


def decode_grant_engram_source_input(payload: object) -> GrantEngramSourceInput:
    """Decode one untrusted source-grant compare-and-swap request."""
    decoded = _decode_source_grant_model(payload, GrantEngramSourceInput)
    if not isinstance(decoded, GrantEngramSourceInput):
        raise ValueError("source grant payload is invalid")
    return decoded


def encode_revoke_engram_source_grant_input(request: RevokeEngramSourceGrantInput) -> ContextUnitPayload:
    """Encode one source-grant revocation compare-and-swap request for Brain."""
    return request.model_dump(mode="json")


def decode_revoke_engram_source_grant_input(payload: object) -> RevokeEngramSourceGrantInput:
    """Decode one untrusted source-grant revocation compare-and-swap request."""
    decoded = _decode_source_grant_model(payload, RevokeEngramSourceGrantInput)
    if not isinstance(decoded, RevokeEngramSourceGrantInput):
        raise ValueError("source grant revocation payload is invalid")
    return decoded


def encode_set_tenant_engram_authority_input(
    request: SetTenantEngramAuthorityInput,
) -> ContextUnitPayload:
    """Encode one tenant publisher compare-and-swap request for Brain."""
    return request.model_dump(mode="json")


def decode_set_tenant_engram_authority_input(payload: object) -> SetTenantEngramAuthorityInput:
    """Decode one untrusted tenant publisher compare-and-swap request."""
    decoded = _decode_source_grant_model(payload, SetTenantEngramAuthorityInput)
    if not isinstance(decoded, SetTenantEngramAuthorityInput):
        raise ValueError("tenant Engram authority payload is invalid")
    return decoded


def decode_engram_source_grant_receipt(payload: object) -> EngramSourceGrantReceipt:
    """Decode the strict Brain-issued receipt for one source-grant CAS change."""
    decoded = _decode_source_grant_model(payload, EngramSourceGrantReceipt)
    if not isinstance(decoded, EngramSourceGrantReceipt):
        raise ValueError("source grant receipt is invalid")
    return decoded


def decode_tenant_engram_authority_receipt(payload: object) -> TenantEngramAuthorityReceipt:
    """Decode the strict Brain-issued receipt for one tenant publisher change."""
    decoded = _decode_source_grant_model(payload, TenantEngramAuthorityReceipt)
    if not isinstance(decoded, TenantEngramAuthorityReceipt):
        raise ValueError("tenant Engram authority receipt is invalid")
    return decoded


def decode_select_engram_sources_receipt(
    payload: object, request: SelectEngramSourcesRequest
) -> SelectEngramSourcesReceipt:
    """Decode a strict source-selection receipt from a protobuf Struct payload."""
    from .engram_operations import normalize_selection_struct_payload

    normalized = normalize_selection_struct_payload(payload)
    receipt = SelectEngramSourcesReceipt.model_validate_json(json_dumps(normalized, ensure_ascii=False))
    if (
        receipt.audience != request.audience
        or receipt.accepted_at_start != request.accepted_at_start
        or receipt.accepted_at_end != request.accepted_at_end
    ):
        raise ValueError("source selection receipt does not match the request")
    if len(receipt.cells) + len(receipt.edges) > request.max_source_refs:
        raise ValueError("source selection receipt exceeds max_source_refs")
    return receipt


_MAX_USER_SOURCE_REFS = 64
_USER_ANALYSIS_MAX_BYTES = 512
_USER_EXCERPT_MAX_BYTES = 4096
_USER_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_USER_UTC_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\Z")


class _UserEngramSelectionModel(StrictPayloadModel):
    """Closed, immutable and error-redacted User selection wire model."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )


def _user_utc_timestamp(value: object) -> datetime:
    """Parse one strict RFC 3339 UTC timestamp or timezone-aware UTC value."""
    if isinstance(value, str):
        if _USER_UTC_ISO.fullmatch(value) is None:
            raise ValueError("timestamps must use RFC 3339 UTC with a Z suffix")
        value = datetime.fromisoformat(value[:-1] + "+00:00")
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware UTC values")
    if value.utcoffset() != timedelta(0):
        raise ValueError("timestamps must use UTC")
    return value.astimezone(timezone.utc)


def _text_hash(value: str) -> str:
    """Hash exact UTF-8 text bytes without normalization."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class UserBrainCellSourceEntry(_UserEngramSelectionModel):
    """One exact User BrainCell pin with a bounded internal excerpt."""

    kind: Literal["brain_cell"]
    evidence_ref: EngramEvidenceUuidRef
    source_hash: StrictStr = Field(pattern=_USER_SHA256.pattern)
    source_excerpt: StrictStr = Field(max_length=_USER_EXCERPT_MAX_BYTES, repr=False)
    source_excerpt_hash: StrictStr = Field(pattern=_USER_SHA256.pattern)

    @model_validator(mode="after")
    def validate_excerpt(self) -> Self:
        """Bind the excerpt hash to exact bytes and the reference to its entry kind."""
        if self.evidence_ref.kind != self.kind:
            raise ValueError("User Cell entry kind must match its evidence ref")
        if len(self.source_excerpt.encode("utf-8")) > _USER_EXCERPT_MAX_BYTES:
            raise ValueError("User Cell excerpt exceeds its UTF-8 byte limit")
        if self.source_excerpt_hash != _text_hash(self.source_excerpt):
            raise ValueError("User Cell excerpt hash does not match its exact text")
        return self


class UserCellEdgeSourceEntry(_UserEngramSelectionModel):
    """One exact User CellEdge pin with only bounded edge projection fields."""

    kind: Literal["cell_edge_revision"]
    evidence_ref: CellEdgeRevisionRef
    source_hash: StrictStr = Field(pattern=_USER_SHA256.pattern)
    source_cell_id: UUID
    target_cell_id: UUID
    relation: CellRelation
    weight: FiniteFloat = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_edge_kind(self) -> Self:
        """Bind this projection to the exact CellEdge reference kind."""
        if self.evidence_ref.kind != self.kind:
            raise ValueError("User CellEdge entry kind must match its evidence ref")
        return self


class UserOwnerEvidenceSourceEntry(_UserEngramSelectionModel):
    """One non-Cell User reference with exact owner receipt and safe analysis."""

    kind: Literal[
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
        "execution_trace_artifact",
    ]
    evidence_ref: EngramEvidenceRef
    source_hash: StrictStr = Field(pattern=_USER_SHA256.pattern)
    owner_receipt: EngramEvidenceOwnerReceipt
    analysis: StrictStr = Field(max_length=_USER_ANALYSIS_MAX_BYTES, repr=False)
    analysis_hash: StrictStr = Field(pattern=_USER_SHA256.pattern)

    @model_validator(mode="after")
    def validate_owner_analysis(self) -> Self:
        """Require the exact source owner pin and analysis bytes."""
        if self.evidence_ref.kind != self.kind or not requires_engram_owner_receipt(self.evidence_ref):
            raise ValueError("User owner evidence kind must match an owner-bound evidence ref")
        if self.owner_receipt.evidence_ref != self.evidence_ref or self.owner_receipt.source_hash != self.source_hash:
            raise ValueError("User owner receipt must match the exact evidence ref and source hash")
        if len(self.analysis.encode("utf-8")) > _USER_ANALYSIS_MAX_BYTES:
            raise ValueError("User owner analysis exceeds its UTF-8 byte limit")
        if self.analysis_hash != _text_hash(self.analysis):
            raise ValueError("User owner analysis hash does not match its exact text")
        return self


type UserEngramSourceEntry = Annotated[
    UserBrainCellSourceEntry | UserCellEdgeSourceEntry | UserOwnerEvidenceSourceEntry,
    Field(discriminator="kind"),
]


class SelectUserEngramSourcesRequest(_UserEngramSelectionModel):
    """Bounded owner-authorized User evidence request with C0 window metadata."""

    audience: UserEngramAudience
    window_start: datetime
    window_end: datetime
    max_source_refs: StrictInt = Field(ge=1, le=_MAX_USER_SOURCE_REFS)

    @field_validator("window_start", "window_end", mode="before")
    @classmethod
    def validate_window_timestamp(cls, value: object) -> datetime:
        return _user_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        """Require one non-empty half-open UTC operation window."""
        if self.window_start >= self.window_end:
            raise ValueError("User selection window must be non-empty and half-open")
        return self


class SelectUserEngramSourcesReceipt(_UserEngramSelectionModel):
    """Brain-authenticated bounded User source snapshot bound to one request."""

    audience: UserEngramAudience
    window_start: datetime
    window_end: datetime
    max_source_refs: StrictInt = Field(ge=1, le=_MAX_USER_SOURCE_REFS)
    selected_count: StrictInt = Field(ge=0, le=_MAX_USER_SOURCE_REFS)
    sources: tuple[UserEngramSourceEntry, ...] = Field(max_length=_MAX_USER_SOURCE_REFS)

    @field_validator("sources", mode="before")
    @classmethod
    def normalize_source_array(cls, value: object) -> object:
        """Decode the JSON array as the immutable tuple used by the receipt."""
        if is_json_value(value) and isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("window_start", "window_end", mode="before")
    @classmethod
    def validate_window_timestamp(cls, value: object) -> datetime:
        return _user_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        """Enforce exact source ordering, receipt ownership and selected endpoints."""
        if self.window_start >= self.window_end:
            raise ValueError("User selection receipt window must be non-empty and half-open")
        if self.selected_count != len(self.sources) or self.selected_count > self.max_source_refs:
            raise ValueError("User selection count must match its bounded source tuple")
        identities = tuple(engram_evidence_identity(source.evidence_ref) for source in self.sources)
        if identities != tuple(sorted(set(identities))):
            raise ValueError("User source identities must be strictly sorted and unique")
        selected_cell_ids = {
            source.evidence_ref.id for source in self.sources if isinstance(source, UserBrainCellSourceEntry)
        }
        for source in self.sources:
            if isinstance(source, UserOwnerEvidenceSourceEntry):
                if source.owner_receipt.owner_user_id != self.audience.user_id:
                    raise ValueError("User owner receipt does not match the requested audience")
            elif isinstance(source, UserCellEdgeSourceEntry):
                if source.source_cell_id not in selected_cell_ids or source.target_cell_id not in selected_cell_ids:
                    raise ValueError("User CellEdge endpoints must be selected current Cells")
        return self


def encode_select_user_engram_sources_request(
    request: SelectUserEngramSourcesRequest,
) -> ContextUnitPayload:
    """Encode one validated User source-selection request for the Brain wire."""
    return request.model_dump(mode="json")


def decode_select_user_engram_sources_receipt(
    payload: object,
    request: SelectUserEngramSourcesRequest,
) -> SelectUserEngramSourcesReceipt:
    """Decode and bind one strict Brain User selection receipt to its request."""
    from .engram_operations import normalize_user_selection_struct_payload

    normalized = normalize_user_selection_struct_payload(payload)
    receipt = SelectUserEngramSourcesReceipt.model_validate_json(json_dumps(normalized, ensure_ascii=False))
    if (
        receipt.audience != request.audience
        or receipt.window_start != request.window_start
        or receipt.window_end != request.window_end
        or receipt.max_source_refs != request.max_source_refs
    ):
        raise ValueError("User source selection receipt does not match the request")
    return receipt


EngramServiceAudience = Annotated[
    ProjectEngramAudience | TenantEngramAudience,
    Field(discriminator="kind"),
]


class EngramSourceEligibilityRequest(StrictPayloadModel):
    """Check one exact signed Router candidate audience."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    audience: EngramServiceAudience


class EngramSourceEligibilityReceipt(StrictPayloadModel):
    """Expose only whether the exact candidate currently has an active grant."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    eligible: StrictBool


def encode_engram_source_eligibility_request(
    request: EngramSourceEligibilityRequest,
) -> ContextUnitPayload:
    """Encode the exact Project or Tenant candidate without source metadata."""
    return request.model_dump(mode="json")


def decode_engram_source_eligibility_receipt(
    payload: object,
) -> EngramSourceEligibilityReceipt:
    """Decode the closed boolean-only Brain response."""
    return EngramSourceEligibilityReceipt.model_validate(payload, strict=True)


__all__ = [
    "MAX_ENGRAM_SOURCE_REFS",
    "EngramSelectedCell",
    "EngramServiceAudience",
    "EngramSourceEligibilityReceipt",
    "EngramSourceEligibilityRequest",
    "EngramSelectedEdge",
    "EngramSourceGrantReceipt",
    "EngramSourceKind",
    "EngramSourcePinReceipt",
    "GrantEngramSourceInput",
    "RevokeEngramSourceGrantInput",
    "SelectUserEngramSourcesReceipt",
    "SelectUserEngramSourcesRequest",
    "SelectEngramSourcesReceipt",
    "SelectEngramSourcesRequest",
    "SetTenantEngramAuthorityInput",
    "SourceGrantAudienceKind",
    "SourceGrantState",
    "SourceEndpointRole",
    "TenantEngramAuthorityReceipt",
    "UserBrainCellSourceEntry",
    "UserCellEdgeSourceEntry",
    "UserEngramSourceEntry",
    "UserOwnerEvidenceSourceEntry",
    "decode_select_engram_sources_receipt",
    "decode_engram_source_eligibility_receipt",
    "decode_engram_source_grant_receipt",
    "decode_grant_engram_source_input",
    "decode_revoke_engram_source_grant_input",
    "decode_set_tenant_engram_authority_input",
    "decode_tenant_engram_authority_receipt",
    "decode_select_user_engram_sources_receipt",
    "encode_select_engram_sources_request",
    "encode_engram_source_eligibility_request",
    "encode_grant_engram_source_input",
    "encode_revoke_engram_source_grant_input",
    "encode_set_tenant_engram_authority_input",
    "encode_select_user_engram_sources_request",
]
