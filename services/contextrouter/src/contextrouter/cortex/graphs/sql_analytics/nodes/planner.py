"""Planner node — generates SQL from user question."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from contextrouter.cortex.graphs.sql_analytics.helpers import (
    StepTimer,
    acc_tokens,
    extract_json,
    invoke_model,
    is_debug,
    step,
)
from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState
from contextrouter.modules.models import model_registry

logger = logging.getLogger(__name__)


def make_planner_node(
    *,
    planner_prompt: str,
    default_model_key: str | None,
    pii_masking: bool,
    anonymize_tool: BaseTool | None,
):
    """Create the planner node closure.

    Args:
        planner_prompt: System prompt for SQL generation.
        default_model_key: Fallback model key.
        pii_masking: Whether to mask PII in user messages.
        anonymize_tool: Tool for PII masking (if enabled).
    """

    async def planner_node(state: SqlAnalyticsState):
        # Record pipeline start time on first entry
        updates: dict[str, Any] = {}
        if not state.get("_start_ts"):
            import time

            updates["_start_ts"] = time.monotonic()

        messages = state["messages"]
        metadata = state.get("metadata") or {}
        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)

        # Increment retry count if returning from error or failed validation
        current_retry = state.get("retry_count", 0)
        validation = state.get("validation") or {}
        if state.get("error") or (validation and not validation.get("valid", True)):
            current_retry += 1

        # Prepare context
        sys_msg = SystemMessage(content=planner_prompt)
        history = list(messages)

        # PII masking: anonymize user messages before sending to LLM
        if pii_masking and anonymize_tool:
            session_id = metadata.get("session_id", "sql-analytics")
            masked_history = []
            total_masked = 0
            for msg in history:
                if isinstance(msg, HumanMessage):
                    try:
                        result = await anonymize_tool.ainvoke(
                            {
                                "text": msg.content,
                                "session_id": session_id,
                            }
                        )
                        if isinstance(result, dict):
                            masked_text = result.get("anonymized_text", msg.content)
                            entities = result.get("entities_masked", 0)
                            entity_types = result.get("entity_types", [])
                            total_masked += entities
                            if entities > 0:
                                logger.info(
                                    "pii_mask: %d entities %s | original: '%s' → masked: '%s'",
                                    entities,
                                    entity_types[:5],
                                    msg.content[:120],
                                    masked_text[:120],
                                )
                        else:
                            masked_text = msg.content
                        masked_history.append(HumanMessage(content=masked_text))
                    except Exception as e:
                        logger.warning("PII masking failed, using original: %s", e)
                        masked_history.append(msg)
                else:
                    masked_history.append(msg)
            history = masked_history
            logger.info(
                "pii_masking: %d messages, %d entities masked total",
                len(masked_history),
                total_masked,
            )

        if state.get("error") and state.get("sql"):
            history.append(
                HumanMessage(
                    content=f"Previous SQL failed:\nSQL: {state['sql']}\nError: {state['error']}\nFix it."
                )
            )
        elif validation and not validation.get("valid", True) and state.get("sql"):
            issues = validation.get("issues", [])
            issues_text = "\n".join(f"- {i}" for i in issues[:5])
            history.append(
                HumanMessage(
                    content=(
                        f"SQL verifier found issues:\n{issues_text}\n\n"
                        f"Previous SQL:\n{state['sql']}\n\nFix the SQL."
                    )
                )
            )

        # Extract user question for trace request
        user_q = ""
        for m in reversed(history):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break

        timer = StepTimer()
        try:
            with timer:
                response, usage = await invoke_model(llm, [sys_msg, *history])
            data = extract_json(response.content)
            logger.info(
                "planner_node: keys=%s, sql_len=%d",
                list(data.keys())[:5],
                len(data.get("sql", "")),
            )
            if is_debug():
                logger.debug("planner_node: LLM content[:500]=%s", response.content[:500])

            token_acc = acc_tokens(state, usage)

            if not data:
                return {
                    **updates,
                    "error": "Failed to parse JSON response from planner",
                    "sql": "",
                    "retry_count": current_retry,
                    "iteration": current_retry + 1,
                    "_token_usage": token_acc,
                    "_steps": [
                        step(
                            "planner",
                            status="error",
                            reason="json_parse_failed",
                            timer=timer,
                            request={"question": user_q[:1000]},
                            result={"raw": response.content[:500]},
                        )
                    ],
                }

            generated_sql = data.get("sql", "")
            return {
                **updates,
                "sql": generated_sql,
                "purpose": data.get("purpose", ""),
                "format": data.get("format", "table"),
                "error": "",
                "messages": [response],
                "retry_count": current_retry,
                "iteration": current_retry + 1,
                "_token_usage": token_acc,
                "_steps": [
                    step(
                        "planner",
                        timer=timer,
                        request={"question": user_q[:1000]},
                        result={
                            "sql": generated_sql[:500],
                            "purpose": data.get("purpose", ""),
                            "format": data.get("format", ""),
                        },
                        sql_len=len(generated_sql),
                    )
                ],
            }
        except Exception as e:
            return {
                **updates,
                "error": str(e),
                "retry_count": current_retry,
                "_steps": [
                    step(
                        "planner",
                        status="error",
                        timer=timer,
                        request={"question": user_q[:1000]},
                    )
                ],
            }

    return planner_node


__all__ = ["make_planner_node"]
