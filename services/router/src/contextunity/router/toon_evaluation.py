"""Test-only standard-TOON feasibility receipts; never a Router runtime selector."""

from __future__ import annotations

import math
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import JsonValue
from pydantic import ConfigDict, Field, StrictInt

EvaluationResult = Literal["pending", "pass", "fail", "unavailable"]
TOON_EVAL_MODEL_KEY = "openai/gpt-5.6-luna"
TOON_EVAL_RESPONSE_MODEL = "gpt-5.6-luna"
FallbackReason = Literal[
    "adapter_unavailable",
    "semantic_mismatch",
    "answer_mismatch",
    "invalid_provider_usage",
    "model_mismatch",
    "insufficient_saving",
]


class RepresentationReceipt(StrictPayloadModel):
    """Privacy-safe outcome for one representation; it deliberately omits payloads."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scenario_id: str = Field(pattern=r"^(engram|search|graph)-0[1-4]$")
    tool_name: Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"]
    shape: Literal["engram", "search", "graph"]
    representation: Literal["json", "toon"]
    utf8_bytes: StrictInt = Field(ge=0)
    provider_model: str | None = None
    input_tokens: StrictInt | None = Field(default=None, ge=0)
    answer_result: EvaluationResult = "pending"
    fallback_reason: FallbackReason | None = None


class ToonEvaluationReceipt(StrictPayloadModel):
    """Aggregate no-promotion receipt derived from one authorized JSON tool result."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scenario_id: str
    semantic_equal: bool
    json_receipt: RepresentationReceipt
    toon_receipt: RepresentationReceipt
    result: EvaluationResult
    fallback_reason: FallbackReason | None = None


@dataclass(frozen=True)
class ToonCandidateAdapter:
    """Pinned test-runner boundary; callers provide official encode and strict decode."""

    encode: Callable[[JsonValue], str]
    decode: Callable[[str], JsonValue]


@dataclass(frozen=True)
class ToolScenario:
    """One already-authorized tool result retained only while the evaluator runs."""

    scenario_id: str
    tool_name: Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"]
    shape: Literal["engram", "search", "graph"]
    result: JsonValue
    expected_answer: JsonValue


@dataclass(frozen=True)
class ProviderAnswer:
    """Minimal provider evidence returned by an injected test gateway."""

    response_model: str | None
    input_tokens: object
    answer: JsonValue


class EvaluationGateway(Protocol):
    """Test-only provider seam; prompts contain one representation and no expected answer."""

    def ask(
        self, *, representation: Literal["json", "toon"], payload: str, scenario_id: str
    ) -> ProviderAnswer: ...


class CorpusPreflight(Protocol):
    """Official corpus gate injected by the Node reference runner test boundary."""

    def __call__(self) -> bool: ...


def json_values_equal(left: JsonValue, right: JsonValue) -> bool:
    """Compare JSON recursively without Python's boolean-as-integer equivalence."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            json_values_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            json_values_equal(left[key], right[key]) for key in left
        )
    return left == right


def _receipt(
    *,
    scenario_id: str,
    tool_name: Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"],
    shape: Literal["engram", "search", "graph"],
    representation: Literal["json", "toon"],
    payload: str,
) -> RepresentationReceipt:
    return RepresentationReceipt(
        scenario_id=scenario_id,
        tool_name=tool_name,
        shape=shape,
        representation=representation,
        utf8_bytes=len(payload.encode("utf-8")),
    )


def evaluate_authorized_result(
    *,
    scenario_id: str,
    tool_name: Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"],
    shape: Literal["engram", "search", "graph"],
    result: JsonValue,
    adapter: ToonCandidateAdapter,
    toon_candidate: str | None = None,
) -> ToonEvaluationReceipt:
    """Create equal-information candidates from exactly one already-authorized result."""
    json_candidate = json_dumps(result, sort_keys=True, ensure_ascii=False)
    try:
        encoded = toon_candidate if toon_candidate is not None else adapter.encode(result)
        decoded = adapter.decode(encoded)
    except (
        OSError,
        TimeoutError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        TypeError,
        ValueError,
    ):
        json_receipt = _receipt(
            scenario_id=scenario_id,
            tool_name=tool_name,
            shape=shape,
            representation="json",
            payload=json_candidate,
        )
        toon_receipt = _receipt(
            scenario_id=scenario_id,
            tool_name=tool_name,
            shape=shape,
            representation="toon",
            payload="",
        )
        return ToonEvaluationReceipt(
            scenario_id=scenario_id,
            semantic_equal=False,
            json_receipt=json_receipt,
            toon_receipt=toon_receipt,
            result="unavailable",
            fallback_reason="adapter_unavailable",
        )
    json_receipt = _receipt(
        scenario_id=scenario_id,
        tool_name=tool_name,
        shape=shape,
        representation="json",
        payload=json_candidate,
    )
    toon_receipt = _receipt(
        scenario_id=scenario_id,
        tool_name=tool_name,
        shape=shape,
        representation="toon",
        payload=encoded,
    )
    equal = json_values_equal(decoded, result)
    reason: FallbackReason | None = None if equal else "semantic_mismatch"
    return ToonEvaluationReceipt(
        scenario_id=scenario_id,
        semantic_equal=equal,
        json_receipt=json_receipt,
        toon_receipt=toon_receipt,
        result="pending" if equal else "fail",
        fallback_reason=reason,
    )


def material_saving_threshold(json_input_tokens: int) -> int:
    """Return the frozen aggregate threshold; byte counts never enter promotion."""
    return max(32, math.ceil(json_input_tokens * 0.15))


def record_provider_outcome(
    receipt: RepresentationReceipt,
    *,
    response_model: str | None,
    input_tokens: object,
    answer_correct: bool,
) -> RepresentationReceipt:
    """Record only provider-returned model/usage evidence and an exact-answer result."""
    valid_tokens = (
        isinstance(input_tokens, int) and not isinstance(input_tokens, bool) and input_tokens >= 0
    )
    if response_model != TOON_EVAL_RESPONSE_MODEL or not valid_tokens:
        return receipt.model_copy(
            update={
                "provider_model": response_model,
                "input_tokens": input_tokens if valid_tokens else None,
                "answer_result": "unavailable",
                "fallback_reason": "model_mismatch"
                if response_model != TOON_EVAL_RESPONSE_MODEL
                else "invalid_provider_usage",
            }
        )
    return receipt.model_copy(
        update={
            "provider_model": response_model,
            "input_tokens": input_tokens,
            "answer_result": "pass" if answer_correct else "fail",
            "fallback_reason": None if answer_correct else "answer_mismatch",
        }
    )


def no_promotion_for_savings(
    *, json_input_tokens: int | None, toon_input_tokens: int | None
) -> FallbackReason | None:
    """Reject absent usage or a candidate below the frozen aggregate threshold."""
    if json_input_tokens is None or toon_input_tokens is None:
        return "invalid_provider_usage"
    return (
        None
        if json_input_tokens - toon_input_tokens >= material_saving_threshold(json_input_tokens)
        else "insufficient_saving"
    )


def evaluate_paired_scenarios(
    scenarios: tuple[ToolScenario, ...],
    *,
    adapter: ToonCandidateAdapter,
    gateway: EvaluationGateway,
    corpus_preflight: CorpusPreflight,
) -> tuple[ToonEvaluationReceipt, ...]:
    """Evaluate two transient representations per authorized scenario through an injected gateway."""
    if len(scenarios) != 12:
        raise ValueError("the frozen evaluator requires exactly twelve scenarios")
    if not corpus_preflight():
        raise ValueError("official TOON corpus preflight failed")
    receipts: list[ToonEvaluationReceipt] = []
    for scenario in scenarios:
        try:
            toon_payload = adapter.encode(scenario.result)
        except (
            OSError,
            TimeoutError,
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            TypeError,
            ValueError,
        ):
            json_payload = json_dumps(scenario.result, sort_keys=True, ensure_ascii=False)
            receipts.append(
                ToonEvaluationReceipt(
                    scenario_id=scenario.scenario_id,
                    semantic_equal=False,
                    json_receipt=_receipt(
                        scenario_id=scenario.scenario_id,
                        tool_name=scenario.tool_name,
                        shape=scenario.shape,
                        representation="json",
                        payload=json_payload,
                    ),
                    toon_receipt=_receipt(
                        scenario_id=scenario.scenario_id,
                        tool_name=scenario.tool_name,
                        shape=scenario.shape,
                        representation="toon",
                        payload="",
                    ),
                    result="unavailable",
                    fallback_reason="adapter_unavailable",
                )
            )
            continue
        receipt = evaluate_authorized_result(
            scenario_id=scenario.scenario_id,
            tool_name=scenario.tool_name,
            shape=scenario.shape,
            result=scenario.result,
            adapter=adapter,
            toon_candidate=toon_payload,
        )
        if receipt.result != "pending":
            receipts.append(receipt)
            continue
        json_payload = json_dumps(scenario.result, sort_keys=True, ensure_ascii=False)
        json_answer = gateway.ask(
            representation="json", payload=json_payload, scenario_id=scenario.scenario_id
        )
        toon_answer = gateway.ask(
            representation="toon", payload=toon_payload, scenario_id=scenario.scenario_id
        )
        json_receipt = record_provider_outcome(
            receipt.json_receipt,
            response_model=json_answer.response_model,
            input_tokens=json_answer.input_tokens,
            answer_correct=json_values_equal(json_answer.answer, scenario.expected_answer),
        )
        toon_receipt = record_provider_outcome(
            receipt.toon_receipt,
            response_model=toon_answer.response_model,
            input_tokens=toon_answer.input_tokens,
            answer_correct=json_values_equal(toon_answer.answer, scenario.expected_answer),
        )
        reason = json_receipt.fallback_reason or toon_receipt.fallback_reason
        receipts.append(
            receipt.model_copy(
                update={
                    "json_receipt": json_receipt,
                    "toon_receipt": toon_receipt,
                    "result": "pass"
                    if reason is None
                    and json_receipt.answer_result == toon_receipt.answer_result == "pass"
                    else "fail",
                    "fallback_reason": reason,
                }
            )
        )
    return tuple(receipts)


def aggregate_no_promotion(receipts: tuple[ToonEvaluationReceipt, ...]) -> FallbackReason | None:
    """Apply the frozen quality/savings rule without retaining any authorized payload."""
    if len(receipts) != 12 or len({receipt.scenario_id for receipt in receipts}) != 12:
        return "insufficient_saving"
    by_shape: dict[str, list[ToonEvaluationReceipt]] = {"engram": [], "search": [], "graph": []}
    for receipt in receipts:
        by_shape[receipt.json_receipt.shape].append(receipt)
        if not receipt.semantic_equal or receipt.result == "unavailable":
            return receipt.fallback_reason or "semantic_mismatch"
        if (
            receipt.json_receipt.answer_result != "pass"
            or receipt.toon_receipt.answer_result != "pass"
        ):
            return receipt.fallback_reason or "answer_mismatch"
    if any(len(group) != 4 for group in by_shape.values()):
        return "insufficient_saving"
    qualifying = 0
    for group in by_shape.values():
        json_tokens = sum(item.json_receipt.input_tokens or 0 for item in group)
        toon_tokens = sum(item.toon_receipt.input_tokens or 0 for item in group)
        if json_tokens <= 0 or toon_tokens < 0:
            return "invalid_provider_usage"
        if json_tokens - toon_tokens >= material_saving_threshold(json_tokens):
            qualifying += 1
    return None if qualifying >= 2 else "insufficient_saving"
