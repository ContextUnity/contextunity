"""Fail-closed validation for durable BrainCell identity hashes."""

from __future__ import annotations

from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainCellDataContractError


def validate_persisted_braincell_content_hash(
    *,
    tenant_id: str,
    user_id: str | None,
    cell_kind: str,
    source_type: str | None,
    content: str,
    metadata: JsonDict,
    content_hash: str | None,
) -> None:
    """Reject one durable row whose hash is not the Core-owned canonical value."""
    try:
        expected = canonical_braincell_content_hash(
            identity=braincell_identity_input(
                source_type=source_type,
                metadata=metadata,
            ),
            tenant_id=tenant_id,
            user_id=user_id,
            cell_kind=cell_kind,
            content=content,
        )
    except ValueError as exc:
        raise BrainCellDataContractError(
            "Persisted BrainCell identity input violates canonical source policy"
        ) from exc
    if content_hash != expected:
        raise BrainCellDataContractError(
            "Persisted BrainCell content_hash does not match canonical identity"
        )


__all__ = ["validate_persisted_braincell_content_hash"]
