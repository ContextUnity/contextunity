"""Router-local ContextUnit metadata helpers for transformers."""

from __future__ import annotations

from contextunity.core.sdk.payload import get_json_dict
from contextunity.core.types import ContextUnitPayload, JsonDict


def payload_metadata(
    unit_payload: ContextUnitPayload | None,
) -> tuple[ContextUnitPayload, JsonDict]:
    """Return typed payload and L2 metadata dict from a ContextUnit wire payload."""
    payload: ContextUnitPayload = unit_payload or {}
    metadata = get_json_dict(payload, "metadata")
    return payload, metadata


__all__ = ["payload_metadata"]
