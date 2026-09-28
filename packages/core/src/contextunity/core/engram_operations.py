"""Strict service operation contracts for Router Engram consolidation."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Annotated, Literal, Self, TypeAlias
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StrictStr,
    TypeAdapter,
    field_validator,
    model_validator,
)

from ._cell_edge_models import CellEdgeRevisionRef
from .engram_audience import ProjectEngramAudience, TenantEngramAudience, UserEngramAudience
from .engram_provenance import engram_evidence_identity
from .engram_resolution import BrainCellResolutionRef
from .engram_sources import (
    SelectEngramSourcesReceipt,
    SelectUserEngramSourcesReceipt,
    UserBrainCellSourceEntry,
)
from .engram_user_operation_draft import UserServiceEngramDraftV2
from .engrams import (
    ENGRAM_MAX_EVIDENCE_REFS,
    ENGRAM_MAX_LINKED_CELLS,
    ENGRAM_MAX_MARKDOWN_BYTES,
    EngramKind,
)
from .parsing import json_dumps
from .sdk.types import ContextUnitPayload, StrictPayloadModel
from .types import is_json_dict, is_object_dict, is_object_sequence

EngramServiceAudience: TypeAlias = Annotated[
    UserEngramAudience | ProjectEngramAudience | TenantEngramAudience,
    Field(discriminator="kind"),
]
EngramServiceSelection: TypeAlias = SelectEngramSourcesReceipt | SelectUserEngramSourcesReceipt
EngramServiceEvidenceRef: TypeAlias = Annotated[
    BrainCellResolutionRef | CellEdgeRevisionRef,
    Field(discriminator="kind"),
]
EngramOperationFailureCode: TypeAlias = Literal[
    "no_eligible_sources",
    "no_change",
    "capture_unavailable",
    "provider_failed",
    "commit_conflict",
    "usage_invalid",
    "budget_exceeded",
    "invalid_output",
    "source_stale",
]
EngramOperationStatus: TypeAlias = Literal[
    "running",
    "committed",
    "no_change",
    "retryable_failure",
    "rejected",
    "interrupted",
]
EngramOperationFinishStatus: TypeAlias = Literal["no_change", "retryable_failure", "rejected"]

_FAILURE_CODES_BY_STATUS = {
    "no_change": frozenset({"no_eligible_sources", "no_change"}),
    "retryable_failure": frozenset({"capture_unavailable", "provider_failed", "commit_conflict"}),
    "rejected": frozenset({"usage_invalid", "budget_exceeded", "invalid_output", "source_stale"}),
}


def _exact_struct_integer(value: object, field_name: str) -> object:
    """Convert only finite integral Struct doubles at named integer fields."""
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"{field_name} must be an exact finite integer")
        return int(value)
    return value


def _normalize_struct_rows(rows: object, field_names: tuple[str, ...]) -> object:
    """Normalize selected integer keys in Struct row objects only."""
    if not is_object_sequence(rows):
        return rows
    normalized_rows: list[object] = []
    for row in rows:
        if not is_object_dict(row):
            normalized_rows.append(row)
            continue
        normalized_row = dict(row)
        for field_name in field_names:
            if field_name in normalized_row:
                normalized_row[field_name] = _exact_struct_integer(normalized_row[field_name], field_name)
        normalized_rows.append(normalized_row)
    return normalized_rows


def _normalize_selection_struct_integers(selection: object) -> object:
    """Normalize only selected-source receipt revisions represented as doubles."""
    if not is_object_dict(selection):
        return selection
    normalized = dict(selection)
    if "tenant_authority_revision" in normalized:
        normalized["tenant_authority_revision"] = _exact_struct_integer(
            normalized["tenant_authority_revision"], "selection.tenant_authority_revision"
        )
    for key in ("cells", "edges"):
        if key in normalized:
            normalized[key] = _normalize_struct_rows(normalized[key], ("grant_revision", "tenant_authority_revision"))
    return normalized


def normalize_selection_struct_payload(payload: object) -> object:
    """Normalize exact Struct revision paths in a selected-source receipt."""
    return _normalize_selection_struct_integers(payload)


def _normalize_user_artifact_ref(reference: object, field_path: str) -> object:
    """Normalize exact v1 artifact byte-count fields inside one User evidence ref."""
    if not is_object_dict(reference) or reference.get("kind") != "execution_trace_artifact":
        return reference
    normalized = dict(reference)
    artifact_ref = normalized.get("artifact_ref")
    if not is_object_dict(artifact_ref):
        return normalized
    normalized_artifact = dict(artifact_ref)
    for field_name in ("request_bytes", "response_bytes"):
        if field_name in normalized_artifact:
            normalized_artifact[field_name] = _exact_struct_integer(
                normalized_artifact[field_name], f"{field_path}.artifact_ref.{field_name}"
            )
    normalized["artifact_ref"] = normalized_artifact
    return normalized


def _normalize_user_owner_receipt(receipt: object, field_path: str) -> object:
    """Normalize the exact integer paths nested in one User owner receipt."""
    if not is_object_dict(receipt):
        return receipt
    normalized = dict(receipt)
    if "evidence_ref" in normalized:
        normalized["evidence_ref"] = _normalize_user_artifact_ref(
            normalized["evidence_ref"], f"{field_path}.evidence_ref"
        )
    source_scope = normalized.get("source_scope")
    if is_object_dict(source_scope) and "max_depth" in source_scope:
        normalized_scope = dict(source_scope)
        normalized_scope["max_depth"] = _exact_struct_integer(
            normalized_scope["max_depth"], f"{field_path}.source_scope.max_depth"
        )
        normalized["source_scope"] = normalized_scope
    return normalized


def normalize_user_selection_struct_payload(payload: object) -> object:
    """Normalize exact integer paths in a strict User source-selection receipt."""
    if not is_object_dict(payload):
        return payload
    normalized = dict(payload)
    for field_name in ("max_source_refs", "selected_count"):
        if field_name in normalized:
            normalized[field_name] = _exact_struct_integer(normalized[field_name], f"user_selection.{field_name}")
    sources = normalized.get("sources")
    if not is_object_sequence(sources):
        return normalized
    normalized_sources: list[object] = []
    for index, source in enumerate(sources):
        if not is_object_dict(source):
            normalized_sources.append(source)
            continue
        source_path = f"user_selection.sources[{index}]"
        normalized_source = dict(source)
        if "evidence_ref" in normalized_source:
            normalized_source["evidence_ref"] = _normalize_user_artifact_ref(
                normalized_source["evidence_ref"], f"{source_path}.evidence_ref"
            )
        if "owner_receipt" in normalized_source:
            normalized_source["owner_receipt"] = _normalize_user_owner_receipt(
                normalized_source["owner_receipt"], f"{source_path}.owner_receipt"
            )
        normalized_sources.append(normalized_source)
    normalized["sources"] = normalized_sources
    return normalized


def _normalize_selection_bound_struct_payload(payload: object) -> object:
    """Normalize only exact selected-source receipt revision paths."""
    if not is_object_dict(payload):
        return payload
    normalized = dict(payload)
    if "selection" in normalized:
        normalized["selection"] = _normalize_selection_struct_integers(normalized["selection"])
    return normalized


def _normalize_expected_revision(payload: object) -> object:
    """Normalize the one paired CAS revision field when present."""
    if not is_object_dict(payload) or "expected_revision" not in payload:
        return payload
    normalized = dict(payload)
    normalized["expected_revision"] = _exact_struct_integer(normalized["expected_revision"], "expected_revision")
    return normalized


def normalize_attempt_struct_payload(payload: object) -> object:
    """Normalize exact Struct integer paths in an operation attempt request."""
    return _normalize_expected_revision(_normalize_selection_bound_struct_payload(payload))


def normalize_finalize_struct_payload(payload: object) -> object:
    """Normalize exact Struct integer paths for commit, never non-commit finish."""
    normalized = _normalize_selection_bound_struct_payload(payload)
    if is_object_dict(normalized) and normalized.get("action") == "commit":
        return _normalize_expected_revision(normalized)
    return normalized


def _normalize_user_operation_selection(payload: object) -> object:
    """Normalize the nested owner receipt only for the tagged User variant."""
    if not is_object_dict(payload):
        return payload
    selection = payload.get("selection")
    if not is_object_dict(selection):
        return payload
    audience = selection.get("audience")
    if not is_object_dict(audience) or audience.get("kind") != "user":
        return payload
    normalized = dict(payload)
    normalized["selection"] = normalize_user_selection_struct_payload(selection)
    return normalized


def normalize_user_operation_attempt_struct_payload(payload: object) -> object:
    """Keep P/T Struct normalization unchanged and normalize User receipts exactly."""
    return _normalize_user_operation_selection(normalize_attempt_struct_payload(payload))


def normalize_user_operation_finalize_struct_payload(payload: object) -> object:
    """Keep P/T finalize normalization unchanged and normalize User receipts exactly."""
    return _normalize_user_operation_selection(normalize_finalize_struct_payload(payload))


def normalize_receipt_struct_payload(payload: object) -> object:
    """Normalize exact operation receipt integer paths represented as doubles."""
    if not is_object_dict(payload):
        return payload
    normalized = dict(payload)
    for field_name in ("attempt_count", "outcome_revision"):
        if field_name in normalized:
            normalized[field_name] = _exact_struct_integer(normalized[field_name], field_name)
    return normalized


def normalize_commit_draft_variant(
    value: object,
    *,
    user_draft_model: type[BaseModel],
    project_tenant_draft_model: type[BaseModel],
) -> object:
    """Decode the draft using the strict model selected by its exact audience."""
    if not is_object_dict(value):
        return value
    audience = value.get("audience")
    is_user = isinstance(audience, UserEngramAudience) or (is_object_dict(audience) and audience.get("kind") == "user")
    draft = value.get("draft")
    if not is_object_dict(draft):
        return value
    normalized = dict(value)
    normalized["draft"] = (
        user_draft_model.model_validate(dict(draft))
        if is_user
        else project_tenant_draft_model.model_validate(dict(draft))
    )
    selection = normalized.get("selection")
    if is_object_dict(selection):
        selection_model = SelectUserEngramSourcesReceipt if is_user else SelectEngramSourcesReceipt
        normalized["selection"] = selection_model.model_validate_json(json_dumps(selection, ensure_ascii=False))
    return normalized


class _EngramOperationModel(StrictPayloadModel):
    """Closed immutable base for service-only operation payloads."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


def _validated_audit_user_id(value: str) -> str:
    """Require a concrete user identity for audit metadata."""
    if not value.strip() or value.strip() in {"*", "system"}:
        raise ValueError("audit user identity must be non-empty and concrete")
    return value


class UserEngramOperationActorAudit(_EngramOperationModel):
    """Audit identity asserted for an authenticated manual Router user."""

    kind: Literal["user"]
    id: StrictStr

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        return _validated_audit_user_id(value)


class ServiceEngramOperationActorAudit(_EngramOperationModel):
    """Fixed Router service identity used for timer-triggered operations."""

    kind: Literal["service"]
    id: Literal["contextunity.router"]


EngramOperationActorAudit: TypeAlias = Annotated[
    UserEngramOperationActorAudit | ServiceEngramOperationActorAudit,
    Field(discriminator="kind"),
]


class ServiceEngramDraftV2(_EngramOperationModel):
    """Model output allowed to cross the Router to Brain service boundary."""

    markdown: StrictStr = Field(min_length=1)
    kind: EngramKind
    linked_cell_ids: tuple[UUID, ...] = Field(min_length=1, max_length=ENGRAM_MAX_LINKED_CELLS)
    evidence_refs: tuple[EngramServiceEvidenceRef, ...] = Field(min_length=1, max_length=ENGRAM_MAX_EVIDENCE_REFS)
    submitted_confidence: StrictFloat = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_draft(self) -> Self:
        if len(self.markdown.encode("utf-8")) > ENGRAM_MAX_MARKDOWN_BYTES:
            raise ValueError("markdown exceeds the 256 KiB UTF-8 limit")
        if len(set(self.linked_cell_ids)) != len(self.linked_cell_ids):
            raise ValueError("linked_cell_ids must be unique")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("evidence_refs must be unique")
        return self


ServiceEngramDraft: TypeAlias = ServiceEngramDraftV2 | UserServiceEngramDraftV2


class _SelectionBoundEngramOperationRequest(_EngramOperationModel):
    """Operation identity bound to one exact service audience and selection."""

    operation_id: UUID
    audience: EngramServiceAudience
    input_digest_version: Literal[2]
    input_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    selection: EngramServiceSelection

    @model_validator(mode="after")
    def validate_selection_audience(self) -> Self:
        if self.audience != self.selection.audience:
            raise ValueError("operation audience must exactly match the selected-source receipt")
        if isinstance(self.audience, UserEngramAudience) != isinstance(self.selection, SelectUserEngramSourcesReceipt):
            raise ValueError("User operations require the owner-bound selection variant")
        return self


class _SupersessionBoundEngramOperationRequest(_SelectionBoundEngramOperationRequest):
    """Selection-bound operation with an explicit create or supersede intent."""

    previous_engram_id: UUID | None
    expected_revision: StrictInt | None = Field(ge=1)

    @model_validator(mode="after")
    def validate_supersession_pair(self) -> Self:
        if (self.previous_engram_id is None) != (self.expected_revision is None):
            raise ValueError("previous_engram_id and expected_revision must be set or cleared together")
        return self


class RecordEngramOperationAttemptRequest(_SupersessionBoundEngramOperationRequest):
    """Record or replay one selection; caller identity is audit metadata only.

    `initiator_user_id` is supplied only by an authenticated Router handler. It
    does not authenticate this request or become Brain's service/RLS principal;
    timer callers omit it.
    """

    initiator_user_id: StrictStr | None = None

    @field_validator("initiator_user_id")
    @classmethod
    def validate_initiator_user_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validated_audit_user_id(value)

    @model_validator(mode="after")
    def validate_user_actor(self) -> Self:
        if isinstance(self.audience, UserEngramAudience) and self.initiator_user_id != self.audience.user_id:
            raise ValueError("User operation actor must match the exact User audience")
        return self


class GetEngramOperationReceiptRequest(_EngramOperationModel):
    """Read one current receipt within its exact service audience."""

    operation_id: UUID
    audience: EngramServiceAudience


class CommitEngramConsolidation(_SupersessionBoundEngramOperationRequest):
    """Finalize by deriving a canonical Engram command from one service draft."""

    action: Literal["commit"]
    draft: ServiceEngramDraft

    @model_validator(mode="before")
    @classmethod
    def choose_audience_draft_variant(cls, value: object) -> object:
        """Decode User evidence refs with the owner-bound model based on audience kind."""
        return normalize_commit_draft_variant(
            value,
            user_draft_model=UserServiceEngramDraftV2,
            project_tenant_draft_model=ServiceEngramDraftV2,
        )

    @model_validator(mode="after")
    def validate_draft_selection(self) -> Self:
        if isinstance(self.selection, SelectUserEngramSourcesReceipt):
            if not isinstance(self.draft, UserServiceEngramDraftV2):
                raise ValueError("User operations require the strict User draft variant")
            selected_cell_ids = {
                source.evidence_ref.id
                for source in self.selection.sources
                if isinstance(source, UserBrainCellSourceEntry)
            }
            selected_refs = {engram_evidence_identity(source.evidence_ref) for source in self.selection.sources}
            if any(cell_id not in selected_cell_ids for cell_id in self.draft.linked_cell_ids):
                raise ValueError("User draft linked Cells must belong to the exact owner selection")
            if any(engram_evidence_identity(reference) not in selected_refs for reference in self.draft.evidence_refs):
                raise ValueError("User draft evidence must belong to the exact owner selection")
            return self
        if not isinstance(self.draft, ServiceEngramDraftV2):
            raise ValueError("Project and Tenant operations require the existing draft variant")
        selected_cell_ids = {cell.cell_id for cell in self.selection.cells}
        if any(str(cell_id) not in selected_cell_ids for cell_id in self.draft.linked_cell_ids):
            raise ValueError("draft linked cells must belong to the selected-source receipt")

        selected_edges = {
            (edge.edge_id, edge.revision_id, edge.content_hash.removeprefix("sha256:")) for edge in self.selection.edges
        }
        for evidence_ref in self.draft.evidence_refs:
            if isinstance(evidence_ref, BrainCellResolutionRef):
                if str(evidence_ref.id) not in selected_cell_ids:
                    raise ValueError("draft BrainCell evidence must belong to the selected-source receipt")
                continue
            identity = (str(evidence_ref.edge_id), str(evidence_ref.revision_id), evidence_ref.content_hash)
            if identity not in selected_edges:
                raise ValueError("draft CellEdge evidence must exactly match a selected revision")
        return self


class FinishEngramConsolidation(_SelectionBoundEngramOperationRequest):
    """Finalize one non-committing terminal outcome with a closed safe code."""

    action: Literal["finish"]
    status: EngramOperationFinishStatus
    failure_code: EngramOperationFailureCode

    @model_validator(mode="after")
    def validate_safe_code(self) -> Self:
        if self.failure_code not in _FAILURE_CODES_BY_STATUS[self.status]:
            raise ValueError("failure_code is not allowed for the requested terminal status")
        return self


FinalizeEngramConsolidationRequest: TypeAlias = Annotated[
    CommitEngramConsolidation | FinishEngramConsolidation,
    Field(discriminator="action"),
]
_FINALIZE_ADAPTER: TypeAdapter[FinalizeEngramConsolidationRequest] = TypeAdapter(FinalizeEngramConsolidationRequest)


def _encode_json_object(payload: object) -> str:
    """Serialize one finite JSON object for strict Pydantic wire validation."""
    if not is_json_dict(payload):
        raise ValueError("operation payload must be a finite JSON object")
    return json_dumps(payload, ensure_ascii=False)


class EngramOperationReceipt(_EngramOperationModel):
    """Receipt with actor audit metadata, separate from the authorization principal."""

    operation_id: UUID
    audience: EngramServiceAudience
    actor_audit: EngramOperationActorAudit
    input_digest_version: Literal[2]
    input_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    attempt_count: StrictInt = Field(ge=1)
    first_attempt_at: datetime
    last_attempt_at: datetime
    status: EngramOperationStatus
    failure_code: EngramOperationFailureCode | None = None
    engram_id: UUID | None = None
    outcome_revision: StrictInt | None = Field(default=None, ge=1)
    output_digest: StrictStr | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_receipt_shape(self) -> Self:
        if (
            self.first_attempt_at.tzinfo is None
            or self.first_attempt_at.utcoffset() != timedelta(0)
            or self.last_attempt_at.tzinfo is None
            or self.last_attempt_at.utcoffset() != timedelta(0)
        ):
            raise ValueError("attempt timestamps must be timezone-aware UTC")
        if self.first_attempt_at > self.last_attempt_at:
            raise ValueError("first_attempt_at must not follow last_attempt_at")
        has_engram_id = self.engram_id is not None
        has_revision = self.outcome_revision is not None
        if has_engram_id != has_revision:
            raise ValueError("engram_id and outcome_revision must be paired")
        if self.status == "committed":
            if not (has_engram_id and self.output_digest is not None and self.failure_code is None):
                raise ValueError("committed receipts require the Engram revision and output digest")
        elif has_engram_id or has_revision:
            raise ValueError("non-committed receipts cannot name an Engram revision")
        elif self.status in {"running", "interrupted"}:
            if self.failure_code is not None or self.output_digest is not None:
                raise ValueError("running and interrupted receipts cannot carry outcome metadata")
        elif (
            self.failure_code is None
            or self.failure_code not in _FAILURE_CODES_BY_STATUS[self.status]
            or self.output_digest is not None
        ):
            raise ValueError("terminal non-commit receipt requires its matching safe failure code")
        return self


def encode_record_engram_operation_attempt_request(
    request: RecordEngramOperationAttemptRequest,
) -> ContextUnitPayload:
    """Encode one strict operation-attempt request."""
    return request.model_dump(mode="json")


def decode_record_engram_operation_attempt_request(payload: object) -> RecordEngramOperationAttemptRequest:
    """Decode untrusted operation-attempt payload before service authorization."""
    normalized = normalize_user_operation_attempt_struct_payload(payload)
    return RecordEngramOperationAttemptRequest.model_validate_json(_encode_json_object(normalized))


def encode_get_engram_operation_receipt_request(request: GetEngramOperationReceiptRequest) -> ContextUnitPayload:
    """Encode one exact-audience operation receipt lookup."""
    return request.model_dump(mode="json")


def decode_get_engram_operation_receipt_request(payload: object) -> GetEngramOperationReceiptRequest:
    """Decode untrusted operation receipt lookup before service authorization."""
    return GetEngramOperationReceiptRequest.model_validate_json(_encode_json_object(payload))


def encode_finalize_engram_consolidation_request(request: FinalizeEngramConsolidationRequest) -> ContextUnitPayload:
    """Encode one tagged commit or safe terminal operation outcome."""
    return request.model_dump(mode="json")


def decode_finalize_engram_consolidation_request(payload: object) -> FinalizeEngramConsolidationRequest:
    """Decode untrusted tagged operation finalization before service authorization."""
    normalized = normalize_user_operation_finalize_struct_payload(payload)
    return _FINALIZE_ADAPTER.validate_json(_encode_json_object(normalized))


def encode_engram_operation_receipt(receipt: EngramOperationReceipt) -> ContextUnitPayload:
    """Encode the privacy-safe current operation receipt."""
    return receipt.model_dump(mode="json")


def decode_engram_operation_receipt(payload: object) -> EngramOperationReceipt:
    """Decode the strict current operation receipt returned by Brain."""
    normalized = normalize_receipt_struct_payload(payload)
    return EngramOperationReceipt.model_validate_json(_encode_json_object(normalized))


__all__ = (
    "CommitEngramConsolidation",
    "EngramOperationFailureCode",
    "EngramOperationActorAudit",
    "EngramOperationFinishStatus",
    "EngramOperationReceipt",
    "EngramOperationStatus",
    "EngramServiceEvidenceRef",
    "EngramServiceAudience",
    "FinalizeEngramConsolidationRequest",
    "FinishEngramConsolidation",
    "GetEngramOperationReceiptRequest",
    "RecordEngramOperationAttemptRequest",
    "ServiceEngramDraftV2",
    "decode_engram_operation_receipt",
    "decode_finalize_engram_consolidation_request",
    "decode_get_engram_operation_receipt_request",
    "decode_record_engram_operation_attempt_request",
    "encode_engram_operation_receipt",
    "encode_finalize_engram_consolidation_request",
    "encode_get_engram_operation_receipt_request",
    "encode_record_engram_operation_attempt_request",
)
