"""Memory handlers - episodes and facts."""

from __future__ import annotations

from contextcore import get_context_unit_logger

from ...core.exceptions import grpc_error_handler
from ...payloads import AddEpisodePayload, UpsertFactPayload
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    validate_token_for_write,
)

logger = get_context_unit_logger(__name__)


class MemoryHandlersMixin:
    """Mixin for episodic and entity memory handlers."""

    @grpc_error_handler
    async def AddEpisode(self, request, context):
        """Persist a conversation turn into Episodic memory."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context)
        params = AddEpisodePayload(**unit.payload)

        # Ensure trace_id is stored in metadata for traceability
        metadata = params.metadata.copy() if params.metadata else {}
        if unit.trace_id:
            metadata["trace_id"] = str(unit.trace_id)
        if unit.provenance:
            metadata["provenance"] = list(unit.provenance)

        await self.storage.add_episode(
            id=str(unit.unit_id),
            user_id=params.user_id,
            tenant_id=params.tenant_id,
            session_id=params.session_id,
            content=params.content,
            metadata=metadata,
        )
        return make_response(
            payload={"success": True},
            parent_unit=unit,  # Inherit trace_id and extend provenance
            provenance=["brain:add_episode"],
        )

    @grpc_error_handler
    async def UpsertFact(self, request, context):
        """Update Entity memory with persistent user facts."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context)
        params = UpsertFactPayload(**unit.payload)

        await self.storage.upsert_fact(
            user_id=params.user_id,
            key=params.key,
            value=params.value,
            confidence=params.confidence,
            source_id=params.source_id,
        )
        return make_response(
            payload={"success": True},
            parent_unit=unit,  # Inherit trace_id and extend provenance
            provenance=["brain:upsert_fact"],
        )


__all__ = ["MemoryHandlersMixin"]
