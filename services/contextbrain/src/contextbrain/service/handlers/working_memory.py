"""Working memory handlers — Redis-backed hot state per session.

Exposes SetWorkingMemory / GetWorkingMemory RPCs.
"""

from __future__ import annotations

from contextcore import get_context_unit_logger
from contextcore.permissions import Permissions

from ...core.exceptions import grpc_error_handler
from ...payloads import GetWorkingMemoryPayload, SetWorkingMemoryPayload
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    validate_tenant_access,
    validate_token_for_read,
    validate_token_for_write,
)

logger = get_context_unit_logger(__name__)


class WorkingMemoryHandlersMixin:
    """Mixin for Redis-backed working memory handlers."""

    @grpc_error_handler
    async def SetWorkingMemory(self, request, context):
        """Store a value in working memory (Redis)."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.MEMORY_WRITE)
        params = SetWorkingMemoryPayload(**unit.payload)
        validate_tenant_access(token, params.tenant_id, context)

        if not hasattr(self, "redis_store") or self.redis_store is None:
            return make_response(
                payload={"success": False, "error": "Redis not configured"},
                parent_unit=unit,
                provenance=["brain:set_working_memory"],
            )

        await self.redis_store.set_working_memory(
            tenant_id=params.tenant_id,
            session_id=params.session_id,
            key=params.key,
            value=params.value,
            ttl=params.ttl_seconds,
        )

        return make_response(
            payload={"success": True},
            parent_unit=unit,
            provenance=["brain:set_working_memory"],
        )

    @grpc_error_handler
    async def GetWorkingMemory(self, request, context):
        """Retrieve a value from working memory (Redis)."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.MEMORY_READ)
        params = GetWorkingMemoryPayload(**unit.payload)
        validate_tenant_access(token, params.tenant_id, context)

        if not hasattr(self, "redis_store") or self.redis_store is None:
            return make_response(
                payload={"found": False, "error": "Redis not configured"},
                parent_unit=unit,
                provenance=["brain:get_working_memory"],
            )

        value = await self.redis_store.get_working_memory(
            tenant_id=params.tenant_id,
            session_id=params.session_id,
            key=params.key,
        )

        return make_response(
            payload={
                "found": value is not None,
                "key": params.key,
                "value": value,
            },
            parent_unit=unit,
            provenance=["brain:get_working_memory"],
        )


__all__ = ["WorkingMemoryHandlersMixin"]
