"""Verifier node — validates SQL correctness using LLM.

Pure domain logic: builds verification prompt from SQL + results, parses LLM
validation response. Infrastructure concerns (PII, token scoping) are handled
by make_secure_node at the graph compilation layer.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import LLMExecutionError, ModelError
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables.config import RunnableConfig
from pydantic import BaseModel

from contextunity.router.cortex.compiler.platform_tools.helpers.sql import (
    ValidationDict,
    acc_tokens,
    extract_json,
    invoke_model,
)
from contextunity.router.cortex.compiler.state_routing import read_state_input, read_state_str
from contextunity.router.cortex.config_resolution import get_node_attr
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.models import model_registry


class SqlVerifierConfig(BaseModel, frozen=True):
    """Platform tool config for registry validation."""

    model_config = {"extra": "forbid"}

    strict_mode: bool = True


logger = get_contextunit_logger(__name__)


async def verify_sql(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Validate SQL correctness using LLM.

    Reads all configuration from graph state keys:
        - verifier_prompt: system prompt (skips verification if missing)
        - model_key: LLM model identifier
        - sql: the generated SQL to verify
        - sql_result: execution results (rows, columns, row_count)
        - messages: conversation history (to extract user question)
        - metadata.project_config: project-level overrides
    """
    verifier_prompt = read_state_input(state, "verifier_prompt")
    if not verifier_prompt:
        return {"dynamic": {"validation": {"valid": True}}}

    sql = read_state_input(state, "sql")
    sql_result = read_state_input(state, "sql_result", default={}) or {}
    if not sql or not sql_result:
        return {"dynamic": {"validation": {"valid": True}}}

    # Extract user question from messages
    user_q = ""
    for m in reversed(state["messages"]):
        if isinstance(m, HumanMessage):
            user_q = m.content if isinstance(m.content, str) else str(m.content)
            break
        elif isinstance(m, dict) and m.get("role") == "user":
            user_q = str(m.get("content", ""))
            break

    columns = sql_result.get("columns", []) if isinstance(sql_result, dict) else []
    rows = sql_result.get("rows", [])[:5] if isinstance(sql_result, dict) else []
    row_count = sql_result.get("row_count", len(rows)) if isinstance(sql_result, dict) else 0

    prompt = (
        f"Запит користувача: {user_q}\n"
        f"SQL: {sql}\n"
        f"Колонки: {columns}\n"
        f"Перші рядки ({len(rows)}):\n{json.dumps(rows, ensure_ascii=False, default=str)}\n"
        f"Всього рядків: {row_count}"
    )

    model_key = read_state_str(state, "model_key")
    llm = model_registry.get_llm_with_fallback(model_key)

    try:
        metadata = state.get("metadata") or {}
        project_config_raw = metadata.get("project_config", {})
        project_config = project_config_raw if isinstance(project_config_raw, Mapping) else {}
        prompt_version = get_node_attr(project_config, "verifier", "prompt_version")

        messages = [SystemMessage(content=verifier_prompt), HumanMessage(content=prompt)]
        response, usage = await invoke_model(
            llm, messages, config=config, prompt_version=prompt_version
        )
        response_content = (
            response.content if isinstance(response.content, str) else str(response.content)
        )

        data = extract_json(response_content)
        issues = data.get("issues", [])
        logger.info("verify_sql: valid=%s, issues=%d", data.get("valid"), len(issues))
        if issues and not data.get("valid", True):
            logger.warning("verify_sql: issues=%s", issues[:3])

        validation: ValidationDict = {
            "valid": bool(data.get("valid", True)),
        }
        reason = data.get("reason")
        if isinstance(reason, str):
            validation["reason"] = reason
        hints = data.get("hints")
        if isinstance(hints, list):
            validation["hints"] = [str(h) for h in hints]
        if isinstance(issues, list):
            validation["issues"] = [str(i) for i in issues]

        return {
            "dynamic": {"validation": validation},
            "_token_usage": acc_tokens(state, usage),
        }
    except (LLMExecutionError, ModelError) as e:
        logger.warning("Verifier LLM call failed (treating as valid): %s", e)
        return {
            "dynamic": {"validation": {"valid": True, "warning": "Verifier unavailable"}},
        }
    except (ValueError, KeyError, TypeError) as e:
        logger.warning("Verifier response parsing failed (treating as valid): %s", e)
        return {
            "dynamic": {"validation": {"valid": True, "warning": "Verifier parse error"}},
        }


__all__ = ["SqlVerifierConfig", "verify_sql"]
