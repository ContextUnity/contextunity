"""Closed payload contracts for Brain's unary RetrieveContext RPC."""

from uuid import uuid4

import pytest
from contextunity.core import (
    FactProjection,
    MarkdownContextItem,
    RetrieveContextBudget,
    RetrieveContextExplanation,
    RetrieveContextRequest,
    RetrieveContextResult,
    ViewContextItem,
)
from contextunity.core.context_retrieval import (
    decode_retrieve_context_request,
    decode_retrieve_context_result,
    encode_retrieve_context_request,
    encode_retrieve_context_result,
)
from contextunity.core.search_cells import SearchCellsGateOffError
from contextunity.core.types import JsonDict, JsonValue
from pydantic import ValidationError

pytestmark = pytest.mark.unit

_HASH = "a" * 64
_REQUEST: JsonDict = {"query_text": "  what changed?  ", "scope": {"mode": "tenant"}, "budget": {}}
_EXPLANATION: JsonDict = {
    "outcome": "context_applied",
    "source": "graph",
    "fallback": "none",
    "matched_ref_count": 1,
}


def _item() -> JsonDict:
    return {
        "kind": "markdown",
        "engram_id": str(uuid4()),
        "revision": 1,
        "source_hash": _HASH,
        "parent_content_hash": _HASH,
        "text": "Current bounded context",
    }


def _view_item() -> JsonDict:
    return {
        "kind": "view",
        "engram_id": str(uuid4()),
        "revision": 1,
        "source_hash": _HASH,
        "parent_content_hash": _HASH,
        "view_content_hash": _HASH,
        "lines": [{"line_id": "l1", "text": "One bounded line"}],
    }


def _result(*, decision: str = "applied") -> JsonDict:
    return {
        "decision": decision,
        "items": [] if decision == "gate_off" else [_item()],
        "facts": [] if decision == "gate_off" else [{"key": "status", "value": "current"}],
        "explanation": _EXPLANATION,
    }


def test_request_is_exact_three_field_shape_and_strips_query_text() -> None:
    request = decode_retrieve_context_request(_REQUEST)

    assert request.query_text == "what changed?"
    assert encode_retrieve_context_request(request) == {
        "query_text": "what changed?",
        "scope": {"mode": "tenant"},
        "budget": {
            "max_keyword_cells": 50,
            "max_semantic_cells": 20,
            "max_engrams": 5,
            "max_graph_hops": 3,
            "max_facts": 20,
            "rrf_enabled": False,
            "rrf_k": 60,
            "max_context_bytes": 65_536,
        },
    }


def test_budget_object_is_required_even_though_its_fields_have_defaults() -> None:
    with pytest.raises(ValidationError):
        RetrieveContextRequest.model_validate({"query_text": "q", "scope": {"mode": "tenant"}})


@pytest.mark.parametrize("field", ("tenant_id", "user_id", "token", "filter", "metadata", "extra"))
def test_request_rejects_authority_and_unknown_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        RetrieveContextRequest.model_validate({**_REQUEST, field: "untrusted"})


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("max_keyword_cells", 0),
        ("max_keyword_cells", 101),
        ("max_keyword_cells", True),
        ("max_keyword_cells", 1.5),
        ("max_keyword_cells", "50"),
        ("max_semantic_cells", -1),
        ("max_semantic_cells", 101),
        ("max_engrams", 0),
        ("max_engrams", 51),
        ("max_graph_hops", 0),
        ("max_graph_hops", 6),
        ("max_facts", 0),
        ("max_facts", 101),
        ("rrf_k", 0),
        ("rrf_k", 1001),
        ("max_context_bytes", 1023),
        ("max_context_bytes", 65_537),
        ("rrf_enabled", "true"),
        ("rrf_enabled", 1),
        ("unknown", 1),
    ),
)
def test_budget_rejects_values_outside_frozen_bounds(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        RetrieveContextBudget.model_validate({field: value})


def test_request_decoder_normalizes_only_integral_struct_numbers() -> None:
    payload: JsonDict = {
        **_REQUEST,
        "scope": {"mode": "descendants", "path": "system.docs", "max_depth": 4.0},
        "budget": {"max_keyword_cells": 51.0, "max_context_bytes": 2_048.0},
    }
    request = decode_retrieve_context_request(payload)
    assert request.budget.max_keyword_cells == 51
    assert request.scope.max_depth == 4

    for value in (True, 51.5, "51"):
        with pytest.raises(ValidationError):
            RetrieveContextBudget.model_validate({"max_keyword_cells": value})


@pytest.mark.parametrize("query_text", ("", "   ", "q" * 8_193, "q" * 8_192 + " "))
def test_request_rejects_blank_or_overlong_query(query_text: str) -> None:
    with pytest.raises(ValidationError):
        RetrieveContextRequest.model_validate({**_REQUEST, "query_text": query_text})


@pytest.mark.parametrize("value", (True, 1.5, "1"))
def test_request_rejects_boolean_fractional_and_string_scope_depth(value: JsonValue) -> None:
    with pytest.raises(ValidationError):
        RetrieveContextRequest.model_validate(
            {
                **_REQUEST,
                "scope": {"mode": "descendants", "path": "system.docs", "max_depth": value},
            }
        )


def test_request_budget_is_closed_frozen_and_validates_scope() -> None:
    request = RetrieveContextRequest.model_validate(
        {
            **_REQUEST,
            "scope": {"mode": "descendants", "path": "system.docs", "max_depth": 4},
            "budget": {"max_semantic_cells": 0, "rrf_enabled": True},
        }
    )
    assert request.budget.max_semantic_cells == 0
    assert request.scope.max_depth == 4
    with pytest.raises(ValidationError):
        RetrieveContextRequest.model_validate({**_REQUEST, "scope": {"mode": "tenant", "path": "system"}})
    with pytest.raises(ValidationError):
        setattr(request, "query_text", "mutated")


def test_result_round_trips_both_discriminated_item_shapes() -> None:
    payload = _result()
    payload["items"] = [_item(), _view_item()]
    result = decode_retrieve_context_result(payload)

    assert isinstance(result.items[0], MarkdownContextItem)
    assert isinstance(result.items[1], ViewContextItem)
    assert encode_retrieve_context_result(result) == payload


def test_result_rejects_unknown_fields_invalid_items_and_duplicate_facts() -> None:
    view_without_lines = _view_item()
    view_without_lines["lines"] = []
    invalid_payloads: tuple[JsonDict, ...] = (
        {**_result(), "unexpected": True},
        {**_result(), "items": [{**_item(), "debug": True}]},
        {**_result(), "items": [{**_item(), "kind": "unknown"}]},
        {**_result(), "items": [view_without_lines]},
        {**_result(), "items": [{**_item(), "text": "   "}]},
        {**_result(), "facts": [{"key": "x", "value": "1"}, {"key": "x", "value": "2"}]},
    )
    for payload in invalid_payloads:
        with pytest.raises(ValidationError):
            RetrieveContextResult.model_validate(payload)

    view_payload = _view_item()
    view_payload["lines"] = [
        {"line_id": "same", "text": "first"},
        {"line_id": "same", "text": "second"},
    ]
    with pytest.raises(ValidationError):
        ViewContextItem.model_validate(view_payload)

    first_item = _item()
    duplicate_parent = _view_item()
    duplicate_parent["engram_id"] = first_item["engram_id"]
    with pytest.raises(ValidationError):
        RetrieveContextResult.model_validate({**_result(), "items": [first_item, duplicate_parent]})


@pytest.mark.parametrize("value", (True, 1.5, "1"))
def test_result_rejects_boolean_fractional_and_string_integer_fields(value: JsonValue) -> None:
    payload = _result()
    payload["items"] = [{**_item(), "revision": value}]
    with pytest.raises(ValidationError):
        RetrieveContextResult.model_validate(payload)

    payload = _result()
    payload["explanation"] = {**_EXPLANATION, "matched_ref_count": value}
    with pytest.raises(ValidationError):
        RetrieveContextResult.model_validate(payload)


def test_result_decoder_normalizes_integral_struct_numbers() -> None:
    payload = _result()
    payload["items"] = [{**_item(), "revision": 1.0}]
    payload["explanation"] = {**_EXPLANATION, "matched_ref_count": 1.0}

    result = decode_retrieve_context_result(payload)

    assert result.items[0].revision == 1
    assert result.explanation.matched_ref_count == 1

    with pytest.raises(ValidationError):
        RetrieveContextExplanation.model_validate({**_EXPLANATION, "matched_ref_count": True})


def test_fact_projection_has_exact_bounds_and_result_gate_off_reuses_sdk_error() -> None:
    assert FactProjection(key="k", value="").value == ""
    with pytest.raises(ValidationError):
        FactProjection(key="", value="x")
    with pytest.raises(ValidationError):
        FactProjection(key="k", value="x" * 4_097)

    result = RetrieveContextResult.model_validate(_result(decision="gate_off"))
    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        result.require_applied()

    invalid_gate_off = _result(decision="gate_off")
    invalid_gate_off["facts"] = [{"key": "status", "value": "current"}]
    with pytest.raises(ValidationError):
        RetrieveContextResult.model_validate(invalid_gate_off)

    invalid_gate_off = _result()
    invalid_gate_off["decision"] = "gate_off"
    invalid_gate_off["facts"] = []
    with pytest.raises(ValidationError):
        RetrieveContextResult.model_validate(invalid_gate_off)
