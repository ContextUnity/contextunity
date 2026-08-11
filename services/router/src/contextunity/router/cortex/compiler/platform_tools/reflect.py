"""Reflection node for conversation memory without terminal trace ownership."""

from __future__ import annotations

from typing import ClassVar

from contextunity.core import get_contextunit_logger
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, ConfigDict

from contextunity.router.core import get_core_config
from contextunity.router.core.memory import MemoryManager
from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
    resolve_tenant_from_state,
)
from contextunity.router.cortex.types import GraphState, StateUpdate, extract_message_content


class ReflectConfig(BaseModel, frozen=True):
    """Platform tool config for registry validation."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    model: str | None = None


logger = get_contextunit_logger(__name__)


async def reflect_interaction(state: GraphState) -> StateUpdate:
    """Persist conversation memory; terminal trace persistence happens later."""
    config = get_core_config()
    metadata = state.get("metadata", {})
    user_id = metadata.get("user_id", "anonymous")
    tenant_id = resolve_tenant_from_state(state, binding="router_reflect")
    manager = MemoryManager(config, tenant_id=tenant_id)
    session_id = state.get("session_id", "")
    platform = state.get("platform", "")

    last_user_msg = ""
    last_ai_msg = ""
    for message in reversed(state.get("messages", [])):
        if isinstance(message, HumanMessage) and not last_user_msg:
            last_user_msg = extract_message_content(message)
        if isinstance(message, AIMessage) and not last_ai_msg:
            last_ai_msg = extract_message_content(message)
        if last_user_msg and last_ai_msg:
            break

    if last_user_msg:
        summary = f"User asked: {last_user_msg[:200]}... AI responded: {last_ai_msg[:200]}..."
        try:
            _ = await manager.record_conversation(
                user_id=user_id,
                content=summary,
                session_id=session_id,
                metadata={
                    "full_query": last_user_msg[:500],
                    "platform": platform,
                },
            )
        except Exception as error:
            logger.error("Failed to record conversation_record: %s", error)

    return {}


__all__ = ["ReflectConfig", "reflect_interaction"]
