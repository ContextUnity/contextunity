"""Strict M11 request and operation-reference contracts for Router."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from .engram_operations import EngramServiceAudience
from .parsing import json_dumps
from .types import ContextUnitPayload, is_json_dict


class _RouterEngramConsolidationModel(BaseModel):
    """Shared closed, immutable JSON contract settings."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


class EngramConsolidationRequest(_RouterEngramConsolidationModel):
    """M11 trigger request/v1: operation ID and explicit Project/Tenant audience."""

    operation_id: UUID
    audience: EngramServiceAudience


class OperationRef(_RouterEngramConsolidationModel):
    """M11 status/explain reference/v1 to one explicit-audience operation."""

    kind: Literal["operation"]
    operation_id: UUID
    audience: EngramServiceAudience


def encode_engram_consolidation_request(request: EngramConsolidationRequest) -> ContextUnitPayload:
    """Encode the exact trigger body accepted by the Router M11 RPC."""
    return request.model_dump(mode="json")


def decode_engram_consolidation_request(payload: object) -> EngramConsolidationRequest:
    """Strictly decode an untrusted Router M11 trigger body."""
    if not is_json_dict(payload):
        raise ValueError("Engram consolidation request must be a finite JSON object")
    encoded = json_dumps(payload, ensure_ascii=False)
    return EngramConsolidationRequest.model_validate_json(encoded)


def encode_operation_ref(reference: OperationRef) -> ContextUnitPayload:
    """Encode the exact status/explain reference accepted by Router."""
    return reference.model_dump(mode="json")


def decode_operation_ref(payload: object) -> OperationRef:
    """Strictly decode an untrusted M11 operation reference."""
    if not is_json_dict(payload):
        raise ValueError("Engram operation reference must be a finite JSON object")
    encoded = json_dumps(payload, ensure_ascii=False)
    return OperationRef.model_validate_json(encoded)


__all__ = [
    "EngramConsolidationRequest",
    "OperationRef",
    "decode_engram_consolidation_request",
    "decode_operation_ref",
    "encode_engram_consolidation_request",
    "encode_operation_ref",
]
