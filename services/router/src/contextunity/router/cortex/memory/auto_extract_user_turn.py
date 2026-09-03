"""Durable user-turn append before auto-extract scheduling."""

from __future__ import annotations

from contextunity.core.exceptions import (
    ConfigurationError,
    ContextUnityError,
    SecurityError,
)
from contextunity.core.narrowing import as_str
from pydantic import ValidationError

from contextunity.router.cortex.types import GraphState

from .auto_extract_contracts import compute_conversation_hash
from .auto_extract_policy import messages_from_state
from .auto_extract_runtime import (
    AutoExtractRuntimePorts,
    default_auto_extract_runtime_ports,
    maybe_schedule_auto_extract,
)

_APPEND_RECOVERABLE: tuple[type[BaseException], ...] = (
    OSError,
    TimeoutError,
    ConnectionError,
    RuntimeError,
    ValueError,
    TypeError,
    ValidationError,
    ConfigurationError,
    ContextUnityError,
    SecurityError,
)


def maybe_schedule_auto_extract_on_user_turn(
    *,
    state: GraphState,
    ports: AutoExtractRuntimePorts | None = None,
) -> None:
    """Persist the user turn, then schedule extraction from its durable ref."""
    messages = messages_from_state(state)
    if not messages:
        return
    runtime = ports or default_auto_extract_runtime_ports()

    async def _append_and_schedule() -> None:
        from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
            resolve_tenant_and_token,
        )

        from .auto_extract import write_auto_extract_dlq

        try:
            tenant_id, access_token = resolve_tenant_and_token(state, binding="auto_extract")
            if not access_token.user_id:
                return
            last_message = messages[-1]
            ref = await runtime.append_conversation(
                tenant_id=tenant_id,
                user_id=access_token.user_id,
                session_id=str(state.get("session_id") or "") or None,
                content=last_message.content,
                graph_run_id=as_str(state.get("trace_id")) or None,
                idempotency_key=(
                    "router:user-turn:"
                    + compute_conversation_hash(messages).removeprefix("sha256:")
                ),
                access_token=access_token,
            )
        except _APPEND_RECOVERABLE as exc:
            await write_auto_extract_dlq(
                exc,
                event_type="conversation_append_failed",
                error_code="extract.conversation_append_failed",
                tenant_id=as_str(state.get("tenant_id")) or "unknown",
                graph_run_id=as_str(state.get("trace_id")) or None,
                conversation_record_id=None,
                emit_terminal_event=runtime.emit_terminal_event,
            )
            return
        maybe_schedule_auto_extract(
            state=state,
            conversation_record_ref=ref,
            trigger="user_message",
            ports=runtime,
        )

    runtime.schedule_background(_append_and_schedule())


__all__ = ["maybe_schedule_auto_extract_on_user_turn"]
