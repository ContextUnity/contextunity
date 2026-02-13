"""Helper functions for gRPC service."""

from __future__ import annotations

import uuid
from typing import Optional

import grpc
from contextcore import (
    ContextToken,
    ContextUnit,
    context_unit_pb2,
    extract_token_from_grpc_metadata,
)
from contextbrain.core.tokens import AccessManager


def parse_unit(request) -> ContextUnit:
    """Parse protobuf request to ContextUnit."""
    return ContextUnit.from_protobuf(request)


# Re-export from contextcore for backward compatibility
extract_token_from_context = extract_token_from_grpc_metadata


def validate_token_for_read(unit: ContextUnit, token: Optional[ContextToken], context: grpc.ServicerContext) -> None:
    """Validate ContextToken for read operations.
    
    Raises:
        grpc.RpcError if token is invalid or missing required permissions
    """
    from contextbrain.core import get_core_config
    
    config = get_core_config()
    if not config.security.enabled:
        return  # Security disabled, skip validation
    
    if token is None:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing ContextToken")
        return
    
    if token.is_expired():
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "ContextToken expired")
        return
    
    access = AccessManager.from_core_config()
    try:
        access.verify_unit_read(unit, token)
    except PermissionError as e:
        context.abort(grpc.StatusCode.PERMISSION_DENIED, str(e))


def validate_token_for_write(unit: ContextUnit, token: Optional[ContextToken], context: grpc.ServicerContext) -> None:
    """Validate ContextToken for write operations.
    
    Raises:
        grpc.RpcError if token is invalid or missing required permissions
    """
    from contextbrain.core import get_core_config
    
    config = get_core_config()
    if not config.security.enabled:
        return  # Security disabled, skip validation
    
    if token is None:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing ContextToken")
        return
    
    if token.is_expired():
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "ContextToken expired")
        return
    
    access = AccessManager.from_core_config()
    try:
        access.verify_unit_write(unit, token)
    except PermissionError as e:
        context.abort(grpc.StatusCode.PERMISSION_DENIED, str(e))


def make_response(
    payload: dict,
    trace_id: str | UUID | None = None,
    provenance: list[str] | None = None,
    parent_unit: ContextUnit | None = None,
) -> bytes:
    """Create ContextUnit response protobuf.
    
    Args:
        payload: Response payload data
        trace_id: Trace identifier (inherited from parent_unit if None)
        provenance: Provenance chain (extended from parent_unit if None)
        parent_unit: Optional parent ContextUnit to inherit trace_id/provenance from
    
    Returns:
        Serialized protobuf bytes
    """
    from uuid import UUID
    
    # Inherit trace_id from parent if not provided
    if trace_id is None and parent_unit:
        trace_id = parent_unit.trace_id
    elif isinstance(trace_id, str):
        trace_id = UUID(trace_id)
    elif trace_id is None:
        trace_id = uuid.uuid4()
    
    # Extend provenance from parent if provided
    if provenance is None:
        if parent_unit:
            provenance = list(parent_unit.provenance) + ["brain:response"]
        else:
            provenance = ["brain:response"]
    elif parent_unit:
        # Extend parent provenance if both provided
        provenance = list(parent_unit.provenance) + provenance
    
    unit = ContextUnit(
        payload=payload,
        trace_id=trace_id,
        provenance=provenance,
    )
    return unit.to_protobuf(context_unit_pb2)


__all__ = ["parse_unit", "make_response"]
