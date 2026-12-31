"""ContextUnit adapters for the canonical curated Engram API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.authz import get_auth_context
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    EngramServiceAudience,
    FinishEngramConsolidation,
    ServiceEngramDraftV2,
    decode_finalize_engram_consolidation_request,
    decode_get_engram_operation_receipt_request,
    decode_record_engram_operation_attempt_request,
    encode_engram_operation_receipt,
)
from contextunity.core.engram_resolution import (
    decode_resolve_engrams_by_evidence_refs_request,
    encode_resolve_engrams_by_evidence_refs_result,
)
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import (
    EngramSourceEligibilityReceipt,
    EngramSourceEligibilityRequest,
    EngramSourceGrantReceipt,
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    decode_grant_engram_source_input,
    decode_revoke_engram_source_grant_input,
    decode_set_tenant_engram_authority_input,
)
from contextunity.core.engram_view import (
    EngramViewCellsResponse,
    EngramViewExpandResponse,
    EngramViewFocusResponse,
    EngramViewIndex,
    EngramViewRequest,
    EngramViewResponse,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
    GetEngramViewCellsRequest,
    encode_engram_view_response,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramQuery,
    EngramRecord,
    decode_engram_command,
    decode_propose_engram_input,
    encode_engram_record,
)
from contextunity.core.grpc_errors import grpc_error_handler, grpc_stream_error_handler
from contextunity.core.parsing import json_dumps
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import SearchScope, terminal_project_scope_path
from contextunity.core.types import ContextUnitPayload

from contextunity.brain.core.exceptions import (
    BrainCellNotFoundError,
    BrainEngramOperationNotFoundError,
    BrainValidationError,
)
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit as BrainEngramOperationCommit
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.engrams.view_sources import (
    materialize_engram_view_cells,
    materialize_engram_view_source,
)

from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    resolve_tenant_id,
    validate_tenant_access,
    validate_token_for_read,
    validate_token_for_write,
)

_ENGRAM_CONSOLIDATION_PERMISSION = "brain:engram:consolidate"


def _normalize_struct_integer(payload: ContextUnitPayload, field: str) -> ContextUnitPayload:
    """Restore an integral protobuf Struct number before strict model validation."""
    value = payload.get(field)
    if isinstance(value, float) and value.is_integer():
        return {**payload, field: int(value)}
    return payload


class _GetEngramPayload(StrictPayloadModel):
    """Strict identity and caller scope for one authorized Engram read."""

    engram_id: UUID
    scope: SearchScope


@dataclass(frozen=True)
class _AuthorizedEngramViewRead:
    """Read authorization retained for canonical source materialization."""

    view: EngramViewIndex
    record: EngramRecord
    tenant_id: str
    user_id: str
    project_id: str
    scope: SearchScope


class EngramHandlersMixin(BrainHandlerBase):
    """Keep transport decoding and identity binding outside the curator."""

    @grpc_error_handler
    async def SetTenantEngramAuthority(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Set the tenant publisher after dual write/admin and ProjectBound checks."""
        unit = parse_unit(request)
        try:
            command = decode_set_tenant_engram_authority_input(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "tenant Engram authority payload violates the contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token, command.tenant_id)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        _, actor_user_id, actor_project_id = subject.row_keys()
        receipt = await self.storage.set_tenant_engram_authority(
            command=command,
            actor_user_id=actor_user_id,
            actor_project_id=actor_project_id,
        )
        return make_response(payload=receipt.model_dump(mode="json"), parent_unit=unit)

    @grpc_error_handler
    async def GrantEngramSource(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Grant one immutable current source only to the authorized audience."""
        unit = parse_unit(request)
        try:
            command = decode_grant_engram_source_input(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("Engram source grant payload violates the contract") from exc
        receipt = await self._mutate_source_grant(unit, context, command, revoke=False)
        return make_response(payload=receipt.model_dump(mode="json"), parent_unit=unit)

    @grpc_error_handler
    async def RevokeEngramSourceGrant(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Revoke one immutable current source only through its exact audience CAS."""
        unit = parse_unit(request)
        try:
            command = decode_revoke_engram_source_grant_input(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "Engram source revocation payload violates the contract"
            ) from exc
        receipt = await self._mutate_source_grant(unit, context, command, revoke=True)
        return make_response(payload=receipt.model_dump(mode="json"), parent_unit=unit)

    async def _mutate_source_grant(
        self,
        unit: ContextUnit,
        context: grpc.ServicerContext,
        command: GrantEngramSourceInput | RevokeEngramSourceGrantInput,
        *,
        revoke: bool,
    ) -> EngramSourceGrantReceipt:
        """Apply the shared exact token, tenant, and project binding for grant CAS."""
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token, command.tenant_id)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        _, actor_user_id, actor_project_id = subject.row_keys()
        if revoke:
            if not isinstance(command, RevokeEngramSourceGrantInput):
                raise BrainValidationError("Engram source revocation command is invalid")
            return await self.storage.revoke_engram_source_grant(
                command=command, actor_user_id=actor_user_id, actor_project_id=actor_project_id
            )
        if not isinstance(command, GrantEngramSourceInput):
            raise BrainValidationError("Engram source grant command is invalid")
        return await self.storage.grant_engram_source(
            command=command, actor_user_id=actor_user_id, actor_project_id=actor_project_id
        )

    @grpc_error_handler
    async def SelectEngramSources(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return only current grant-backed Project or Tenant source snapshots."""
        unit = parse_unit(request)
        payload = _normalize_struct_integer(unit.payload or {}, "max_source_refs")
        try:
            selection_request = SelectEngramSourcesRequest.model_validate_json(
                json_dumps(payload, ensure_ascii=False)
            )
        except ValueError as exc:
            raise BrainValidationError(
                "Engram source selection payload violates the contract"
            ) from exc
        if not isinstance(
            selection_request.audience, (ProjectEngramAudience, TenantEngramAudience)
        ):
            raise BrainValidationError(
                "service source selection accepts only Project or Tenant audiences"
            )
        binding, _, _ = self._authorize_service_engram(unit, context, selection_request.audience)
        receipt = await self.storage.select_engram_sources(
            request=selection_request, producer_project_id=binding.producer_project_id
        )
        return make_response(payload=receipt.model_dump(mode="json"), parent_unit=unit)

    @grpc_error_handler
    async def CheckEngramSourceEligibility(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return only whether the exact signed Project or Tenant has a current grant."""
        unit = parse_unit(request)
        try:
            eligibility_request = EngramSourceEligibilityRequest.model_validate_json(
                json_dumps(unit.payload or {}, ensure_ascii=False)
            )
        except ValueError as exc:
            raise BrainValidationError("Engram eligibility payload violates the contract") from exc
        binding, _, _ = self._authorize_service_engram(unit, context, eligibility_request.audience)
        eligible = await self.storage.check_engram_source_eligibility(
            audience=eligibility_request.audience,
            producer_project_id=binding.producer_project_id,
        )
        receipt = EngramSourceEligibilityReceipt(eligible=eligible)
        return make_response(payload=receipt.model_dump(mode="json"), parent_unit=unit)

    @grpc_error_handler
    async def RecordEngramOperationAttempt(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Persist one service attempt before model work and replay its exact receipt."""
        unit = parse_unit(request)
        try:
            operation = decode_record_engram_operation_attempt_request(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("Engram operation attempt violates the contract") from exc
        if not isinstance(operation.audience, (ProjectEngramAudience, TenantEngramAudience)):
            raise BrainValidationError(
                "service operation receipts accept only Project or Tenant audiences"
            )
        _, owner, _ = self._authorize_service_engram(unit, context, operation.audience)
        receipt = await self.storage.record_engram_operation_attempt(owner=owner, request=operation)
        return make_response(payload=encode_engram_operation_receipt(receipt), parent_unit=unit)

    @grpc_error_handler
    async def GetEngramOperationReceipt(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Read one durable receipt inside its exact Project or Tenant owner scope."""
        unit = parse_unit(request)
        try:
            query = decode_get_engram_operation_receipt_request(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "Engram operation receipt query violates the contract"
            ) from exc
        if not isinstance(query.audience, (ProjectEngramAudience, TenantEngramAudience)):
            raise BrainValidationError(
                "service operation receipts accept only Project or Tenant audiences"
            )
        _, owner, _ = self._authorize_service_engram(unit, context, query.audience)
        receipt = await self.storage.get_engram_operation_receipt(
            owner=owner, operation_id=query.operation_id, audience=query.audience
        )
        if receipt is None:
            raise BrainEngramOperationNotFoundError()
        return make_response(payload=encode_engram_operation_receipt(receipt), parent_unit=unit)

    @grpc_error_handler
    async def FinalizeEngramConsolidation(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Atomically commit a canonical Engram or persist one closed terminal result."""
        unit = parse_unit(request)
        try:
            operation = decode_finalize_engram_consolidation_request(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "Engram consolidation finalization violates the contract"
            ) from exc
        if not isinstance(operation.audience, (ProjectEngramAudience, TenantEngramAudience)):
            raise BrainValidationError(
                "service operation receipts accept only Project or Tenant audiences"
            )
        if not isinstance(operation.selection, SelectEngramSourcesReceipt):
            raise BrainValidationError(
                "service operation receipts accept only Project or Tenant selections"
            )
        _, owner, subject = self._authorize_service_engram(unit, context, operation.audience)
        if isinstance(operation, FinishEngramConsolidation):
            receipt = await self.storage.finish_engram_operation(owner=owner, request=operation)
        else:
            existing = await self.storage.get_engram_operation_receipt(
                owner=owner,
                operation_id=operation.operation_id,
                audience=operation.audience,
                expected_input_digest=operation.input_digest,
                expected_selection=operation.selection,
            )
            if existing is None:
                raise BrainValidationError(
                    "Engram operation attempt must be recorded before finalization"
                )
            if existing.status != "running":
                return make_response(
                    payload=encode_engram_operation_receipt(existing), parent_unit=unit
                )
            if not isinstance(operation.draft, ServiceEngramDraftV2):
                raise BrainValidationError(
                    "Project and Tenant operations require the service draft variant"
                )
            try:
                target_scope = (
                    SearchScope(
                        mode="exact",
                        path=terminal_project_scope_path(
                            tenant_id=owner.tenant_id, project_id=owner.project_id
                        ),
                    )
                    if operation.audience.kind == "project"
                    else SearchScope(mode="tenant")
                )
                command = EngramCommand.model_validate(
                    {
                        "operation_id": operation.operation_id,
                        "markdown": operation.draft.markdown,
                        "kind": operation.draft.kind,
                        "linked_cell_ids": operation.draft.linked_cell_ids,
                        "evidence_refs": [
                            reference.model_dump(mode="json")
                            for reference in operation.draft.evidence_refs
                        ],
                        "submitted_confidence": operation.draft.submitted_confidence,
                        "target_scope": target_scope.model_dump(mode="json"),
                        "previous_engram_id": operation.previous_engram_id,
                        "expected_revision": operation.expected_revision,
                    }
                )
            except ValueError as exc:
                raise BrainValidationError(
                    "Engram service draft cannot form a canonical command"
                ) from exc
            commit = BrainEngramOperationCommit(
                operation_id=operation.operation_id,
                input_digest_version=operation.input_digest_version,
                input_digest=operation.input_digest,
                selection=operation.selection,
            )
            outcome = await self.engram_curator.curate_owned_engram_candidate_with_outcome(
                subject=subject,
                owner=owner,
                command=command,
                operation_commit=commit,
            )
            _ = outcome.unwrap_public_record()
            committed = await self.storage.get_engram_operation_receipt(
                owner=owner, operation_id=operation.operation_id, audience=operation.audience
            )
            if committed is None:
                raise BrainEngramOperationNotFoundError()
            receipt = committed
        return make_response(payload=encode_engram_operation_receipt(receipt), parent_unit=unit)

    def _authorize_service_engram(
        self,
        unit: ContextUnit,
        context: grpc.ServicerContext,
        audience: EngramServiceAudience,
    ) -> tuple[EngramServiceBinding, EngramOwner, EngramVerifiedSubject]:
        """Require the exact short-lived Router binding without inventing a user row key."""
        token = extract_token_from_context(context)
        if token is None:
            raise BrainValidationError("Engram service token is required")
        validate_token_for_write(
            unit, token, context, required_permission=_ENGRAM_CONSOLIDATION_PERMISSION
        )
        binding = token.service_binding
        auth_context = get_auth_context()
        if not isinstance(binding, EngramServiceBinding) or auth_context is None:
            raise BrainValidationError("Engram service binding is required")
        if binding.audience != audience:
            raise BrainValidationError("Engram service binding audience does not match the request")
        if audience.kind not in {"project", "tenant"}:
            raise BrainValidationError("service consolidation requires a Project or Tenant owner")
        try:
            binding.validate_token_claims(
                token_id=token.token_id,
                project_binding=token.project_binding,
                allowed_tenants=token.allowed_tenants,
                permissions=token.permissions,
                effective_permissions=token.effective_permissions,
                exp_unix=token.exp_unix,
                iat=token.iat,
                user_id=token.user_id,
                agent_id=token.agent_id,
                token_kind=token.token_kind,
            )
            tenant_id = resolve_tenant_id(token, binding.tenant_id)
            validate_tenant_access(
                token, tenant_id, context, operation="write", record_kind="engram"
            )
            owner = EngramOwner.from_audience(
                audience, producer_project_id=binding.producer_project_id
            )
            subject = EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)
            subject.assert_owner(
                tenant_id=owner.tenant_id,
                user_id=owner.owner_user_id,
                project_id=owner.project_id,
            )
        except (TypeError, ValueError, PermissionError) as exc:
            raise BrainValidationError(
                "Engram service binding violates the closed operation scope"
            ) from exc
        return binding, owner, subject

    @grpc_error_handler
    async def ProposeEngram(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Create a draft only after verified write/admin authorization."""
        unit = parse_unit(request)
        try:
            proposal = decode_propose_engram_input(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("Engram proposal violates the canonical contract") from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self.engram_curator.propose_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            proposal=proposal,
        )
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

    @grpc_error_handler
    async def CurateEngram(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        unit = parse_unit(request)
        try:
            command = decode_engram_command(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError("Engram payload violates the canonical contract") from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self.engram_curator.curate_engram_candidate(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
        )
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

    @grpc_error_handler
    async def GetEngram(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        unit = parse_unit(request)
        try:
            payload = _GetEngramPayload.model_validate(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("GetEngram requires engram_id and scope") from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self.engram_curator.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=str(payload.engram_id),
            scope=payload.scope,
        )
        if record is None:
            raise BrainCellNotFoundError(message="Engram not found")
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

    @grpc_error_handler
    async def ResolveEngramsByEvidenceRefs(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Resolve exact evidence only after binding all authority to the verified token."""
        unit = parse_unit(request)
        try:
            payload = decode_resolve_engrams_by_evidence_refs_request(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "ResolveEngramsByEvidenceRefs payload violates the canonical contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        result = await self.engram_curator.resolve_engrams_by_evidence_refs(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=payload,
        )
        return make_response(
            payload=encode_resolve_engrams_by_evidence_refs_result(result), parent_unit=unit
        )

    @grpc_error_handler
    async def GetEngramView(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return only a valid exact-pinned view under the normal read boundary."""
        unit = parse_unit(request)
        try:
            payload = EngramViewRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError("GetEngramView requires complete parent pins") from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        view = await self.engram_curator.get_engram_view(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=payload,
        )
        if view is None:
            raise BrainCellNotFoundError(message="Engram View not found")
        return make_response(
            payload=encode_engram_view_response(EngramViewResponse(view=view)), parent_unit=unit
        )

    @grpc_error_handler
    async def FocusEngramView(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return one bounded addressable view line after complete pin validation."""
        unit = parse_unit(request)
        try:
            payload = FocusEngramViewRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "FocusEngramView requires a complete pinned line request"
            ) from exc
        authorized = await self._authorized_view(unit, context, payload)
        line = next(
            (item for item in authorized.view.lines if item.line_id == payload.line_id), None
        )
        if line is None:
            raise BrainCellNotFoundError(message="Engram View line not found")
        return make_response(
            payload=EngramViewFocusResponse(line=line).model_dump(mode="json"), parent_unit=unit
        )

    @grpc_error_handler
    async def ExpandEngramView(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Expand a declared closed reference without exposing open source metadata."""
        unit = parse_unit(request)
        try:
            payload = ExpandEngramViewRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "ExpandEngramView requires a complete pinned reference request"
            ) from exc
        authorized = await self._authorized_view(unit, context, payload)
        source = await materialize_engram_view_source(
            storage=self.storage,
            tenant_id=authorized.tenant_id,
            user_id=authorized.user_id,
            project_id=authorized.project_id,
            scope=authorized.scope,
            record=authorized.record,
            view=authorized.view,
            reference=payload.reference,
        )
        if source is None:
            raise BrainCellNotFoundError(message="Engram View source not found")
        return make_response(
            payload=EngramViewExpandResponse(reference=payload.reference, source=source).model_dump(
                mode="json"
            ),
            parent_unit=unit,
        )

    @grpc_error_handler
    async def GetEngramViewCells(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return only requested declared BrainCell references after a pinned view read."""
        unit = parse_unit(request)
        try:
            payload = GetEngramViewCellsRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "GetEngramViewCells requires complete pinned cell ids"
            ) from exc
        authorized = await self._authorized_view(unit, context, payload)
        cells = await materialize_engram_view_cells(
            storage=self.storage,
            tenant_id=authorized.tenant_id,
            user_id=authorized.user_id,
            project_id=authorized.project_id,
            scope=authorized.scope,
            record=authorized.record,
            view=authorized.view,
            cell_ids=payload.cell_ids,
        )
        if cells is None:
            raise BrainCellNotFoundError(message="Engram View cell source not found")
        return make_response(
            payload=EngramViewCellsResponse(cells=tuple(cells)).model_dump(mode="json"),
            parent_unit=unit,
        )

    async def _authorized_view(
        self, unit: ContextUnit, context: grpc.ServicerContext, payload: EngramViewRequest
    ) -> _AuthorizedEngramViewRead:
        """Apply the read token and tenant gate shared by view operations."""
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        authorized = await self.engram_curator.get_authorized_engram_view(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=payload,
        )
        if authorized is None:
            raise BrainCellNotFoundError(message="Engram View not found")
        return _AuthorizedEngramViewRead(
            view=authorized.view,
            record=authorized.record,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            scope=payload.scope,
        )

    @grpc_stream_error_handler
    async def QueryEngrams(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        unit = parse_unit(request)
        try:
            query = EngramQuery.model_validate(
                _normalize_struct_integer(unit.payload or {}, "limit")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "QueryEngrams payload violates the canonical contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        records = await self.engram_curator.query_engrams(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            query=query,
        )
        for record in records:
            yield make_response(payload=encode_engram_record(record), parent_unit=unit)


__all__ = ("EngramHandlersMixin",)
