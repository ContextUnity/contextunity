"""Terminal event and DLQ delivery for auto-extraction."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from contextunity.core.faults import fault_event
from contextunity.core.types import JsonDict
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event


async def emit_auto_extract_event(event_type: str, payload: JsonDict) -> None:
    """Emit an auto-extract event through the production LangChain observer."""
    try:
        dispatch_custom_event(event_type, payload)
    except RuntimeError:
        pass


async def write_auto_extract_dlq(
    exc: BaseException | None,
    *,
    event_type: str,
    error_code: str,
    tenant_id: str,
    graph_run_id: str | None,
    conversation_record_id: str | None,
    retryable: bool = True,
    metadata: JsonDict | None = None,
    emit_terminal_event: Callable[[str, JsonDict], Awaitable[None]] | None = None,
) -> None:
    """Emit one terminal event, then retain the failure in Router DLQ."""
    event = fault_event(
        exc or Exception(error_code),
        event_type=event_type,
        error_code=error_code,
        tenant_id=tenant_id,
        graph_run_id=graph_run_id,
        service="ContextRouter",
        component="auto_extract",
        phase=3,
        retryable=retryable,
        ref_kind="conversation_record" if conversation_record_id else None,
        ref_id=conversation_record_id,
        metadata=metadata or {},
    )
    await (emit_terminal_event or emit_auto_extract_event)(event_type, event)
    await write_router_dlq_event(event)


__all__ = ["emit_auto_extract_event", "write_auto_extract_dlq"]
