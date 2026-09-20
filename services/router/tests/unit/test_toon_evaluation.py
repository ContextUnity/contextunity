"""Non-live semantic and no-promotion checks for the standard-TOON evaluator."""

from __future__ import annotations

from typing import Literal

import pytest
from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonValue

from contextunity.router.toon_evaluation import (
    TOON_EVAL_RESPONSE_MODEL,
    ProviderAnswer,
    ToolScenario,
    ToonCandidateAdapter,
    aggregate_no_promotion,
    evaluate_authorized_result,
    evaluate_paired_scenarios,
    material_saving_threshold,
    no_promotion_for_savings,
    record_provider_outcome,
)


class _Gateway:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def ask(self, *, representation: str, payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls.append((representation, payload, scenario_id))
        return ProviderAnswer(
            response_model=TOON_EVAL_RESPONSE_MODEL,
            input_tokens=100 if representation == "json" else 60,
            answer={"ok": True},
        )


class _BelowThresholdGateway(_Gateway):
    def ask(self, *, representation: str, payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls.append((representation, payload, scenario_id))
        return ProviderAnswer(
            response_model=TOON_EVAL_RESPONSE_MODEL,
            input_tokens=100 if representation == "json" else 90,
            answer={"ok": True},
        )


class _MissingUsageGateway(_Gateway):
    def ask(self, *, representation: str, payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls.append((representation, payload, scenario_id))
        return ProviderAnswer(
            response_model=TOON_EVAL_RESPONSE_MODEL, input_tokens=None, answer={"ok": True}
        )


class _WrongModelGateway(_Gateway):
    def ask(self, *, representation: str, payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls.append((representation, payload, scenario_id))
        return ProviderAnswer(response_model="gpt-4.1-mini", input_tokens=60, answer={"ok": True})


class _ShapeAggregateGateway(_Gateway):
    def ask(self, *, representation: str, payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls.append((representation, payload, scenario_id))
        toon_tokens = 80 if scenario_id.startswith(("engram", "search")) else 90
        return ProviderAnswer(
            response_model=TOON_EVAL_RESPONSE_MODEL,
            input_tokens=100 if representation == "json" else toon_tokens,
            answer={"ok": True},
        )


def test_evaluator_rejects_a_semantically_mutated_standard_candidate() -> None:
    payload: JsonValue = {"results": [{"id": "cell-1", "text": "authorized"}]}
    adapter = ToonCandidateAdapter(
        encode=lambda _: "official-toon-candidate",
        decode=lambda _: {"results": [{"id": "cell-1", "text": "mutated"}]},
    )

    receipt = evaluate_authorized_result(
        scenario_id="search-01",
        tool_name="brain_search",
        shape="search",
        result=payload,
        adapter=adapter,
    )

    assert not receipt.semantic_equal
    assert receipt.result == "fail"
    assert receipt.fallback_reason == "semantic_mismatch"
    assert "authorized" not in receipt.model_dump_json()


def test_missing_provider_usage_is_unavailable_and_never_promotes() -> None:
    receipt = evaluate_authorized_result(
        scenario_id="graph-01",
        tool_name="brain_traverse_cell_graph",
        shape="graph",
        result={"nodes": [], "edges": []},
        adapter=ToonCandidateAdapter(
            encode=lambda _: "nodes[0]:", decode=lambda _: {"nodes": [], "edges": []}
        ),
    )

    outcome = record_provider_outcome(
        receipt.toon_receipt,
        response_model=TOON_EVAL_RESPONSE_MODEL,
        input_tokens=None,
        answer_correct=True,
    )

    assert outcome.answer_result == "unavailable"
    assert outcome.fallback_reason == "invalid_provider_usage"
    assert material_saving_threshold(100) == 32


@pytest.mark.parametrize("input_tokens", [None, True, "12", -1])
def test_malformed_provider_prompt_tokens_are_unavailable(input_tokens: object) -> None:
    receipt = evaluate_authorized_result(
        scenario_id="graph-01",
        tool_name="brain_traverse_cell_graph",
        shape="graph",
        result={"nodes": [], "edges": []},
        adapter=ToonCandidateAdapter(
            encode=lambda _: "nodes[0]:", decode=lambda _: {"nodes": [], "edges": []}
        ),
    )

    outcome = record_provider_outcome(
        receipt.toon_receipt,
        response_model=TOON_EVAL_RESPONSE_MODEL,
        input_tokens=input_tokens,
        answer_correct=True,
    )

    assert outcome.answer_result == "unavailable"
    assert outcome.input_tokens is None
    assert outcome.fallback_reason == "invalid_provider_usage"


def test_omitted_field_and_below_threshold_are_no_promotion() -> None:
    result: JsonValue = {"results": [{"id": "cell-1", "text": "authorized"}]}
    receipt = evaluate_authorized_result(
        scenario_id="search-02",
        tool_name="brain_search",
        shape="search",
        result=result,
        adapter=ToonCandidateAdapter(
            encode=lambda _: "candidate", decode=lambda _: {"results": [{"id": "cell-1"}]}
        ),
    )

    assert receipt.fallback_reason == "semantic_mismatch"
    assert (
        no_promotion_for_savings(json_input_tokens=200, toon_input_tokens=175)
        == "insufficient_saving"
    )
    assert (
        no_promotion_for_savings(json_input_tokens=200, toon_input_tokens=None)
        == "invalid_provider_usage"
    )


def test_evaluator_rejects_boolean_for_numeric_json_value() -> None:
    receipt = evaluate_authorized_result(
        scenario_id="search-03",
        tool_name="brain_search",
        shape="search",
        result={"score": 1},
        adapter=ToonCandidateAdapter(encode=lambda _: "official", decode=lambda _: {"score": True}),
    )

    assert receipt.fallback_reason == "semantic_mismatch"


def test_adapter_failure_is_unavailable_without_a_candidate() -> None:
    receipt = evaluate_authorized_result(
        scenario_id="graph-02",
        tool_name="brain_traverse_cell_graph",
        shape="graph",
        result={"nodes": [], "edges": []},
        adapter=ToonCandidateAdapter(
            encode=lambda _: (_ for _ in ()).throw(TimeoutError()), decode=lambda _: {}
        ),
    )

    assert receipt.result == "unavailable"
    assert receipt.fallback_reason == "adapter_unavailable"


def test_wrong_provider_model_is_unavailable_in_the_final_representation_receipt() -> None:
    receipt = evaluate_authorized_result(
        scenario_id="graph-03",
        tool_name="brain_traverse_cell_graph",
        shape="graph",
        result={"nodes": [], "edges": []},
        adapter=ToonCandidateAdapter(
            encode=lambda _: "official", decode=lambda _: {"nodes": [], "edges": []}
        ),
    )

    outcome = record_provider_outcome(
        receipt.toon_receipt, response_model="gpt-4.1-mini", input_tokens=12, answer_correct=True
    )

    assert outcome.answer_result == "unavailable"
    assert outcome.fallback_reason == "model_mismatch"


def test_typed_gateway_runs_exactly_twenty_four_payloads_without_expected_answers() -> None:
    scenario_specs: tuple[
        tuple[
            Literal["engram", "search", "graph"],
            Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"],
        ],
        ...,
    ] = (
        ("engram", "brain_get_engram"),
        ("search", "brain_search"),
        ("graph", "brain_traverse_cell_graph"),
    )
    scenarios = tuple(
        ToolScenario(
            scenario_id=f"{shape}-0{index}",
            tool_name=tool,
            shape=shape,
            result={"result": index},
            expected_answer={"ok": True},
        )
        for shape, tool in scenario_specs
        for index in range(1, 5)
    )
    gateway = _Gateway()
    adapter = ToonCandidateAdapter(
        encode=lambda value: f"official:{as_json_dict(value)['result']}",
        decode=lambda text: {"result": int(text.split(":")[1])},
    )

    receipts = evaluate_paired_scenarios(
        scenarios, adapter=adapter, gateway=gateway, corpus_preflight=lambda: True
    )

    assert len(gateway.calls) == 24
    assert all("ok" not in payload for _, payload, _ in gateway.calls)
    assert all(receipt.result == "pass" for receipt in receipts)
    assert aggregate_no_promotion(receipts) is None

    below = evaluate_paired_scenarios(
        scenarios, adapter=adapter, gateway=_BelowThresholdGateway(), corpus_preflight=lambda: True
    )
    assert aggregate_no_promotion(below) == "insufficient_saving"

    missing_usage = evaluate_paired_scenarios(
        scenarios, adapter=adapter, gateway=_MissingUsageGateway(), corpus_preflight=lambda: True
    )
    wrong_model = evaluate_paired_scenarios(
        scenarios, adapter=adapter, gateway=_WrongModelGateway(), corpus_preflight=lambda: True
    )
    assert aggregate_no_promotion(missing_usage) == "invalid_provider_usage"
    assert aggregate_no_promotion(wrong_model) == "model_mismatch"

    shape_aggregate = evaluate_paired_scenarios(
        scenarios, adapter=adapter, gateway=_ShapeAggregateGateway(), corpus_preflight=lambda: True
    )
    assert aggregate_no_promotion(shape_aggregate) is None

    semantic_gateway = _Gateway()
    semantic_failure = evaluate_paired_scenarios(
        scenarios,
        adapter=ToonCandidateAdapter(
            encode=adapter.encode,
            decode=lambda text: {"result": int(text.split(":")[1]) + 1},
        ),
        gateway=semantic_gateway,
        corpus_preflight=lambda: True,
    )
    assert not semantic_failure[0].semantic_equal
    assert semantic_gateway.calls == []
    assert aggregate_no_promotion(semantic_failure) == "semantic_mismatch"

    no_corpus_gateway = _Gateway()
    with pytest.raises(ValueError, match="corpus preflight"):
        evaluate_paired_scenarios(
            scenarios, adapter=adapter, gateway=no_corpus_gateway, corpus_preflight=lambda: False
        )
    assert no_corpus_gateway.calls == []
