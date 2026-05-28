"""Shared gRPC service helpers — parse_unit / make_response.

Canonical implementations used by all services. Import from here
instead of duplicating in each service.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from uuid import UUID

from contextunity.core import ContextUnit, SecurityScopes, contextunit_pb2


def parse_unit(request: object) -> ContextUnit:
    """Parse a protobuf request into a ContextUnit.

    Args:
        request: Raw gRPC protobuf request object.

    Returns:
        Deserialized ContextUnit.
    """
    return ContextUnit.from_protobuf(request)


def make_response(
    payload: Mapping[str, object],
    trace_id: str | UUID | None = None,
    security: SecurityScopes | None = None,
    parent_unit: ContextUnit | None = None,
) -> bytes:
    """Create a ContextUnit response protobuf.

    Args:
        payload: Response payload data.
        trace_id: Trace identifier (inherited from parent_unit if None).
        security: Security scopes to attach (optional).
        parent_unit: Parent ContextUnit to inherit trace_id from.

    Returns:
        Serialized protobuf bytes.
    """
    if trace_id is None and parent_unit:
        trace_id = parent_unit.trace_id
    elif isinstance(trace_id, str):
        trace_id = UUID(trace_id)
    elif trace_id is None:
        trace_id = uuid.uuid4()

    unit = ContextUnit(
        payload=dict(payload),
        trace_id=trace_id if isinstance(trace_id, UUID) else uuid.uuid4(),
        security=security or SecurityScopes(),
    )
    return unit.to_protobuf(contextunit_pb2)


__all__ = ["parse_unit", "make_response"]
