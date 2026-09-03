from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from langchain_core.messages import HumanMessage

from contextunity.router.core.exceptions import RouterIntentDetectionError
from contextunity.router.cortex.compiler.platform_tools.intent import detect_intent
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models import ModelRegistry

pytest_plugins = ("tests.unit.intent_node_test_support",)


def _state(message: str, *, data_sources: list[dict[str, str]] | None = None) -> GraphState:
    state: dict[str, object] = {
        "messages": [HumanMessage(content=message)],
        "metadata": {
            "project_config": {
                "graph": {},
                "nodes": [{"name": "detect_intent", "model": "test/intent"}],
            }
        },
    }
    if data_sources is not None:
        state["config"] = {"data_sources": data_sources}
    return require_graph_state(state)


@pytest.mark.asyncio
async def test_detect_intent_parses_structured_payload(
    intent_model_runtime: tuple[ModelRegistry, Callable[[str], None]],
) -> None:
    payload = {
        "intent": "unrecognized-intent",
        "ignore_history": False,
        "cleaned_query": "What is the mastermind principle?",
        "retrieval_queries": ["mastermind principle", "Think and Grow Rich mastermind"],
        "user_language": "en",
        "taxonomy_concepts": ["Mastermind Principle", "Success"],
    }

    registry, configure_response = intent_model_runtime
    configure_response(json.dumps(payload))

    state = _state("What is the mastermind principle?")
    out = await detect_intent(state, registry=registry)
    dynamic = out.get("dynamic")
    assert isinstance(dynamic, dict)

    assert dynamic["intent"] == "rag"
    assert dynamic["intent_text"] == "What is the mastermind principle?"
    assert dynamic["user_language"] == "en"
    assert dynamic["ignore_history"] is False
    assert dynamic["should_retrieve"] is True
    assert dynamic["retrieval_queries"] == [
        "mastermind principle",
        "Think and Grow Rich mastermind",
    ]
    assert dynamic["taxonomy_categories"] == []
    assert dynamic["taxonomy_concepts"] == ["Mastermind Principle", "Success"]


@pytest.mark.asyncio
async def test_detect_intent_strips_json_fence(
    intent_model_runtime: tuple[ModelRegistry, Callable[[str], None]],
) -> None:
    fenced = "```json\n" + json.dumps({"intent": "identity"}) + "\n```"

    registry, configure_response = intent_model_runtime
    configure_response(fenced)

    state = _state("Who are you?")
    out = await detect_intent(state, registry=registry)
    dynamic = out.get("dynamic")
    assert isinstance(dynamic, dict)
    assert dynamic["intent"] == "identity"


@pytest.mark.asyncio
async def test_detect_intent_routes_sql_analytics(
    intent_model_runtime: tuple[ModelRegistry, Callable[[str], None]],
) -> None:
    fenced = "```json\n" + json.dumps({"intent": "sql"}) + "\n```"

    registry, configure_response = intent_model_runtime
    configure_response(fenced)

    state = _state(
        "how many patients were admitted last week in SQL?",
        data_sources=[
            {"type": "vector", "binding": "router_retrieve"},
            {"type": "sql", "binding": "router_sql_plan"},
        ],
    )
    out = await detect_intent(state, registry=registry)
    dynamic = out.get("dynamic")
    assert isinstance(dynamic, dict)
    assert dynamic["intent"] == "sql"
    assert dynamic["intent_route"] == "sql_analytics"


@pytest.mark.asyncio
async def test_detect_intent_rejects_malformed_payload(
    intent_model_runtime: tuple[ModelRegistry, Callable[[str], None]],
) -> None:
    registry, configure_response = intent_model_runtime
    configure_response("not-json")

    state = _state("What is the mastermind principle?")

    with pytest.raises(RouterIntentDetectionError):
        await detect_intent(state, registry=registry)


pytestmark = pytest.mark.ordinary
