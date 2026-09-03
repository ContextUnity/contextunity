"""Contract boundary tests for core L2/L3 seams (stream payload, transformer configure)."""

from __future__ import annotations

from datetime import datetime

import pytest
from contextunity.core import ContextUnit
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_json_dict
from contextunity.core.sdk.interfaces import BaseTransformer, JsonConfigurableTransformer
from contextunity.core.sdk.payload import (
    get_json_value,
    get_object_list,
    get_optional_str,
    get_required_str,
    normalize_tool_result,
    parse_federated_execute,
)
from contextunity.core.sdk.responses import (
    StreamPayload,
    is_progress_event,
    is_result_event,
)
from contextunity.core.types import ContextUnitPayload, is_object_list
from contextunity.router.modules.models.types import ModelRequest, TextPart


class JsonTransformerForTest(JsonConfigurableTransformer):
    async def transform(self, unit: ContextUnit) -> ContextUnit:
        return unit


class OpenTransformerForTest(BaseTransformer):
    async def transform(self, unit: ContextUnit) -> ContextUnit:
        return unit


def test_json_configurable_transformer_accepts_json_params() -> None:
    transformer = JsonTransformerForTest()
    transformer.configure({"mode": "llm", "min_score": 0.5})
    assert transformer.params == {"mode": "llm", "min_score": 0.5}


def test_json_configurable_transformer_rejects_non_json_params() -> None:
    transformer = JsonTransformerForTest()
    params: dict[str, object] = {"when": datetime(2020, 1, 1)}
    with pytest.raises(ConfigurationError, match="JSON object"):
        transformer.configure(params)


def test_base_transformer_allows_non_json_params() -> None:
    """Service overrides may store domain objects — core open bag only."""
    transformer = OpenTransformerForTest()
    sentinel = object()
    transformer.configure({"config": sentinel})
    assert transformer.params["config"] is sentinel


def test_stream_result_guard_accepts_open_graph_state() -> None:
    payload: ContextUnitPayload = {
        "event_type": "result",
        "answer": "hello",
        "citations": [{"id": "1"}],
    }
    assert is_result_event(payload)
    assert get_optional_str(payload, "answer") == "hello"


def test_stream_progress_guard_checks_discriminant_only() -> None:
    payload: StreamPayload = {"event_type": "progress", "node": "summarize", "custom": 1}
    assert is_progress_event(payload)


def test_parse_federated_execute_uses_getters() -> None:
    payload: ContextUnitPayload = {
        "request_id": "req-1",
        "tool": "sql",
        "args": {"sql": "SELECT 1"},
        "caller_tenant": "t1",
        "caller_user": "u1",
    }
    parsed = parse_federated_execute(payload)
    assert parsed["request_id"] == "req-1"
    assert parsed["tool"] == "sql"
    assert get_required_str(parsed["args"], "sql") == "SELECT 1"
    assert parsed["caller_tenant"] == "t1"
    assert parsed["user_id"] == "u1"


def test_get_optional_str_distinguishes_missing_from_empty() -> None:
    payload: ContextUnitPayload = {"present": "", "typed": "abc"}
    assert get_optional_str(payload, "missing") is None
    assert get_optional_str(payload, "present") == ""
    assert get_optional_str(payload, "typed") == "abc"


def test_get_required_str_raises_on_missing_or_empty() -> None:
    payload: ContextUnitPayload = {"present": ""}
    with pytest.raises(ValueError, match="workflow_type is required"):
        get_required_str(payload, "workflow_type")
    assert get_required_str({"workflow_type": "run"}, "workflow_type") == "run"


def test_get_object_list_returns_list_or_empty() -> None:
    assert get_object_list({"args": [1, "a"]}, "args") == [1, "a"]
    assert get_object_list({"args": "bad"}, "args") == []
    assert get_object_list({}, "args") == []


def test_normalize_tool_result_wraps_non_dict() -> None:
    assert normalize_tool_result({"ok": True}) == {"ok": True}
    assert normalize_tool_result(42) == {"result": 42}


def test_get_json_value_preserves_nested_json() -> None:
    payload: ContextUnitPayload = {"fact_value": {"color": "blue"}, "bad": object()}
    assert get_json_value(payload, "fact_value") == {"color": "blue"}
    assert get_json_value(payload, "bad") == ""
    assert get_json_value(payload, "missing") == ""


def test_router_model_request_accepts_recursive_metadata() -> None:
    """End-to-end guard on the real model that crashed the sample_project analytics graph."""
    request = ModelRequest(
        parts=[TextPart(text="hi")],
        metadata={"nested": {"list": [1, 2.5, "x", None, {"deep": True}]}},
    )
    nested = as_json_dict(request.metadata.get("nested"))
    items = nested.get("list")
    assert is_object_list(items)
    assert as_json_dict(items[-1]) == {"deep": True}
