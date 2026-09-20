"""Trace handlers - agent execution traces."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.grpc_errors import grpc_error_handler, grpc_stream_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace import TERMINAL_TRACE_SCHEMA_V1
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound

from ...core.exceptions import BrainValidationError
from ...payloads import GetTracesPayload, LogTracePayload
from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    validate_tenant_access,
    validate_token_for_read,
    validate_token_for_write,
    validate_user_access,
)
from .trace_artifact_hot import TraceArtifactHotHandlersMixin
from .trace_artifact_lifecycle import TraceArtifactLifecycleHandlersMixin


def _validate_project_binding(token: ContextToken | None, project_id: str) -> None:
    binding = token.project_binding if token is not None else None
    if isinstance(binding, ProjectBound) and binding.project_id == project_id:
        return
    if isinstance(binding, PlatformBound):
        raise BrainValidationError("execution traces require a project-bound token")
    raise BrainValidationError("execution trace project binding denied")


class TraceHandlersMixin(
    TraceArtifactHotHandlersMixin,
    TraceArtifactLifecycleHandlersMixin,
    BrainHandlerBase,
):
    """Mixin for agent traces and their separately protected artifacts."""

    @grpc_error_handler
    async def LogTrace(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Finalize one canonical terminal execution trace."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.TRACE_WRITE)
        terminal = LogTracePayload.model_validate(unit.payload or {}).terminal_trace
        validate_tenant_access(
            token,
            terminal.tenant_id,
            context,
            operation="write",
            record_kind="execution_trace",
        )
        _validate_project_binding(token, terminal.project_id)
        validate_user_access(token, terminal.user_id, context)
        terminal_wire = terminal.model_dump(mode="json", exclude_unset=True)
        receipt = await self.storage.finalize_execution_trace(terminal_trace=terminal_wire)
        return make_response(payload=receipt, parent_unit=unit)

    @grpc_stream_error_handler
    async def GetTraces(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        """Get agent traces with required user binding and optional filters."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.TRACE_READ)
        params = GetTracesPayload.model_validate(unit.payload or {})
        validate_tenant_access(token, params.tenant_id, context)
        validate_user_access(token, params.user_id, context)

        rows = await self.storage.get_traces(
            tenant_id=params.tenant_id,
            user_id=params.user_id,
            agent_id=params.agent_id,
            session_id=params.session_id,
            limit=params.limit,
            since=params.since,
        )

        for row in rows:
            if row.get("trace_schema_version") != TERMINAL_TRACE_SCHEMA_V1:
                raise BrainValidationError("stored execution trace is not canonical v1")
            yield make_response(
                payload={
                    "id": str(row.get("id", "")),
                    "agent_id": row.get("agent_id", ""),
                    "session_id": row.get("session_id", ""),
                    "user_id": row.get("user_id", ""),
                    "graph_name": row.get("graph_name", ""),
                    "tool_calls": row.get("tool_calls", []),
                    "token_usage": row.get("token_usage", {}),
                    "timing_ms": row.get("timing_ms"),
                    "security_flags": row.get("security_flags", {}),
                    "metadata": row.get("metadata", {}),
                    "provenance": row.get("provenance", []),
                    "graph_run_id": row.get("graph_run_id", ""),
                    "payload_digest": row.get("payload_digest", ""),
                    "terminal_status": row.get("terminal_status", ""),
                    "terminal_reason": row.get("terminal_reason", ""),
                    "trace_schema_version": TERMINAL_TRACE_SCHEMA_V1,
                    "prompt_evidence": row.get("prompt_evidence", []),
                    "steps": row.get("steps", []),
                    "control_evidence": row.get("control_evidence", {}),
                    "created_at": str(row.get("created_at", "")),
                },
                parent_unit=unit,
            )


__all__ = ["TraceHandlersMixin"]
