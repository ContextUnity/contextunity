"""Planner node — generates SQL from user question."""

from __future__ import annotations

import logging
import uuid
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
from contextrouter.cortex.graphs.sql_analytics.pii import pii_anonymize, pii_deanonymize
from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState
from contextrouter.modules.models import model_registry

logger = logging.getLogger(__name__)


def make_planner_node(
    *,
    planner_prompt: str,
    default_model_key: str | None,
    pii_masking: bool,
    anonymize_tool: BaseTool | None,
    deanonymize_tool: BaseTool | None = None,
):
    """Create the planner node closure.

    Atomic PII flow (when pii_masking=True):
        anonymize user messages → LLM (sees PER_xxxx) → deanonymize SQL output.
        The SQL that leaves this node always contains real names.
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

        # Extract original user question for trace (before anonymization)
        user_q = ""
        for m in reversed(history):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break

        # ── PII session: generate unique ID per graph execution ──
        # On first planner call, create a new session. On retries, reuse it.
        session_id = metadata.get("session_id", "")
        if pii_masking and not session_id:
            session_id = f"pii-{uuid.uuid4().hex[:12]}"
            metadata = {**metadata, "session_id": session_id}
            updates["metadata"] = metadata

        if pii_masking and anonymize_tool:
            masked_history = []
            for msg in history:
                if isinstance(msg, HumanMessage):
                    masked_text = await pii_anonymize(
                        msg.content,
                        tool=anonymize_tool,
                        session_id=session_id,
                    )
                    masked_history.append(HumanMessage(content=masked_text))
                else:
                    masked_history.append(msg)
            history = masked_history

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
            purpose = data.get("purpose", "")

            # ── Deanonymize SQL output — restore PER_xxxx → real names ──
            if pii_masking and deanonymize_tool and generated_sql:
                sql_before = generated_sql
                generated_sql = await pii_deanonymize(
                    generated_sql,
                    tool=deanonymize_tool,
                    session_id=session_id,
                )
                logger.info(
                    "planner deanon SQL: changed=%s, before[50:]=%r, after[50:]=%r",
                    sql_before != generated_sql,
                    sql_before[-50:],
                    generated_sql[-50:],
                )
                if purpose:
                    purpose_before = purpose
                    purpose = await pii_deanonymize(
                        purpose,
                        tool=deanonymize_tool,
                        session_id=session_id,
                    )
                    logger.info(
                        "planner deanon purpose: changed=%s",
                        purpose_before != purpose,
                    )

            return {
                **updates,
                "sql": generated_sql,
                "purpose": purpose,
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
                            "purpose": purpose,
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
