"""Opt-in, evaluation-only live receipt lane for the pinned OpenAI snapshot."""

from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core import TokenBuilder
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonValue, is_json_value
from contextunity.router.core import get_core_config
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import ModelRequest, ModelResponse, ProviderInfo, TextPart, UsageStats
from contextunity.router.toon_evaluation import (
    TOON_EVAL_MODEL_KEY,
    ProviderAnswer,
    RepresentationReceipt,
    ToolScenario,
    ToonEvaluationReceipt,
    aggregate_no_promotion,
    evaluate_paired_scenarios,
)

from tests.integration_inproc.test_router_toon_evaluation import (
    capture_authorized_tool_scenarios,
    official_adapter,
    official_corpus_passes,
)

pytest_plugins = ("tests.integration_inproc.router_brain_fixtures",)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live, pytest.mark.slow]

_ROOT = Path(__file__).parents[3]
_RUNNER = _ROOT / "services/router/tests/toon_reference/runner.mjs"


class _RegisteredOpenAIGateway:
    """Use the normal registry and Chat Completions adapter, never an ad-hoc SDK client."""

    def __init__(self, scenarios: tuple[ToolScenario, ...]) -> None:
        self._model: BaseLLM | None = None
        self._runner: asyncio.Runner | None = None
        self._paths = {scenario.scenario_id: _requested_path(scenario) for scenario in scenarios}
        self.calls = 0

    def open(self) -> None:
        """Create the registered adapter and one persistent event loop for all 24 calls."""
        self._runner = asyncio.Runner()
        self._model = model_registry.create_llm(TOON_EVAL_MODEL_KEY, config=get_core_config())

    def close(self) -> None:
        """Close the one event-loop lifecycle after the paired evaluation completes."""
        if self._runner is not None:
            self._runner.close()
            self._runner = None
        self._model = None

    def ask(self, *, representation: Literal["json", "toon"], payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls += 1
        prompt = (
            "Read exactly one declared tool-result representation. Return only the requested field as JSON; "
            f"requested path: {self._paths[scenario_id]}; representation: {representation}.\n\n{payload}"
        )
        if self._runner is None or self._model is None:
            raise RuntimeError("live evaluation gateway is not open")
        response = self._runner.run(
            self._model.generate(
                ModelRequest(parts=[TextPart(text=prompt)], provider_config={"reasoning_effort": "none"}),
                retry_policy=RetryPolicy(max_attempts=1, backoff="none", retry_on=[]),
            )
        )
        try:
            decoded = json_loads(response.text)
            answer: JsonValue = decoded if is_json_value(decoded) else None
        except ValueError:
            answer = None
        return ProviderAnswer(
            response_model=response.raw_provider.response_model,
            input_tokens=response.usage.input_tokens if response.usage is not None else None,
            answer=answer,
        )


def _requested_path(scenario: ToolScenario) -> str:
    """Keep the assertion fact outside the request while declaring what the model must read."""
    paths = {
        "engram-01": "view.prompt_cache_metadata.parent_revision",
        "engram-02": "view.lines.0.text",
        "engram-03": "view_line_texts",
        "engram-04": "view.references.0.id",
        "search-01": "results.0.id",
        "search-02": "results.0.content",
        "search-03": "results_ids",
        "search-04": "search_summary.effective_scope.path",
        "graph-01": "nodes.0.cell_id",
        "graph-02": "neighbor_ids",
        "graph-03": "edges.0.relation",
        "graph-04": "edges.0.depth",
    }
    return paths[scenario.scenario_id]


def _require_live_operator_evidence() -> None:
    """Fail closed before corpus, Brain, or provider work when the opt-in is incomplete."""
    if os.environ.get("TOON_EVAL_MODEL") != TOON_EVAL_MODEL_KEY:
        pytest.fail(f"unavailable/no-promotion: TOON_EVAL_MODEL must be {TOON_EVAL_MODEL_KEY}")
    if os.environ.get("CU_TEST_ALLOW_DOTENV") != "1":
        pytest.fail("unavailable/no-promotion: CU_TEST_ALLOW_DOTENV=1 is required; zero of 24 calls made")
    if not get_core_config().openai.api_key.strip():
        pytest.fail("unavailable/no-promotion: OPENAI_API_KEY is required; zero of 24 calls made")
    completed = subprocess.run(
        ["node", str(_RUNNER), "corpus"], capture_output=True, text=True, check=False, timeout=30
    )
    if completed.returncode != 0 or not official_corpus_passes():
        pytest.fail("unavailable/no-promotion: official TOON corpus failed; zero of 24 calls made")


def _evaluate_live_scenarios(
    scenarios: tuple[ToolScenario, ...],
    gateway: _RegisteredOpenAIGateway,
) -> tuple[ToonEvaluationReceipt, ...]:
    """Keep the registered client, event loop, and all paired requests in one worker lifecycle."""
    gateway.open()
    try:
        return evaluate_paired_scenarios(
            scenarios,
            adapter=official_adapter(),
            gateway=gateway,
            corpus_preflight=official_corpus_passes,
        )
    finally:
        gateway.close()


def _receipt_representation_summary(receipt: RepresentationReceipt, quality: str) -> str:
    """Return JUnit-safe receipt metadata without a prompt or representation payload."""
    model = receipt.provider_model or "missing"
    tokens = "missing" if receipt.input_tokens is None else f"present:{receipt.input_tokens}"
    reason = receipt.fallback_reason or "none"
    return (
        f"scenario={receipt.scenario_id},representation={receipt.representation},tool={receipt.tool_name},"
        f"shape={receipt.shape},model={model},input_tokens={tokens},answer={receipt.answer_result},"
        f"quality={quality},fallback={reason}"
    )


def _receipt_summary(receipt: ToonEvaluationReceipt) -> str:
    """Render the two privacy-safe receipt rows for normal pytest diagnostics."""
    quality = f"{receipt.result}:semantic_equal={receipt.semantic_equal}"
    return " | ".join(
        (
            _receipt_representation_summary(receipt.json_receipt, quality),
            _receipt_representation_summary(receipt.toon_receipt, quality),
        )
    )


def _failed_receipt_diagnostics(receipts: tuple[ToonEvaluationReceipt, ...], no_promotion: str | None) -> str:
    """List every attributable receipt for a failed or no-promotion live run."""
    affected = (
        receipts if no_promotion is not None else tuple(receipt for receipt in receipts if receipt.result != "pass")
    )
    return "\n".join(_receipt_summary(receipt) for receipt in affected)


def _record_junit_receipt_summary(
    record_testsuite_property: Callable[[str, object], None],
    receipts: tuple[ToonEvaluationReceipt, ...],
    no_promotion: str | None,
) -> str:
    """Record only compact receipt metadata through pytest's xunit2 JUnit seam."""
    compact_summary = "; ".join(_receipt_summary(receipt) for receipt in receipts)
    record_testsuite_property("toon_receipts", compact_summary)
    record_testsuite_property("toon_no_promotion", no_promotion or "none")
    return compact_summary


def test_live_toon_evaluation_rejects_invalid_opt_in_without_calls() -> None:
    """Only an unset variable skips; every other invalid value fails unavailable before setup."""
    live_value = os.environ.get("TOON_EVAL_LIVE")
    if live_value is None:
        pytest.skip("TOON_EVAL_LIVE is unset; no provider calls were made")
    if live_value != "1":
        pytest.fail("unavailable/no-promotion: TOON_EVAL_LIVE must be exactly 1; zero of 24 calls made")


def test_registered_gateway_keeps_twenty_four_attempts_on_one_async_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the persistent adapter lifecycle without contacting a provider."""
    loop_ids: list[int] = []
    retry_attempts: list[int] = []

    class RecordingModel:
        async def generate(self, _request: ModelRequest, *, retry_policy: RetryPolicy) -> ModelResponse:
            loop_ids.append(id(asyncio.get_running_loop()))
            retry_attempts.append(retry_policy.max_attempts)
            return ModelResponse(
                text="1",
                usage=UsageStats(input_tokens=10, output_tokens=1),
                raw_provider=ProviderInfo(
                    provider="openai",
                    model_name="gpt-5.6-luna",
                    model_key=TOON_EVAL_MODEL_KEY,
                    response_model="gpt-5.6-luna",
                ),
            )

    scenario = ToolScenario(
        scenario_id="engram-01",
        tool_name="brain_get_engram",
        shape="engram",
        result={"value": 1},
        expected_answer=1,
    )

    def create_recording_model(*_args: object, **_kwargs: object) -> object:
        return RecordingModel()

    monkeypatch.setattr(model_registry, "create_llm", create_recording_model)
    gateway = _RegisteredOpenAIGateway((scenario,))
    gateway.open()
    try:
        for _ in range(24):
            answer = gateway.ask(representation="json", payload='{"value":1}', scenario_id=scenario.scenario_id)
            assert answer.input_tokens == 10
    finally:
        gateway.close()

    assert gateway.calls == 24
    assert len(set(loop_ids)) == 1
    assert retry_attempts == [1] * 24


def test_receipt_diagnostics_are_attributable_and_non_sensitive() -> None:
    receipt = ToonEvaluationReceipt(
        scenario_id="search-01",
        semantic_equal=True,
        result="fail",
        fallback_reason="answer_mismatch",
        json_receipt=RepresentationReceipt(
            scenario_id="search-01",
            tool_name="brain_search",
            shape="search",
            representation="json",
            utf8_bytes=42,
            provider_model="gpt-5.6-luna",
            input_tokens=17,
            answer_result="fail",
            fallback_reason="answer_mismatch",
        ),
        toon_receipt=RepresentationReceipt(
            scenario_id="search-01",
            tool_name="brain_search",
            shape="search",
            representation="toon",
            utf8_bytes=31,
            provider_model=None,
            input_tokens=None,
            answer_result="unavailable",
            fallback_reason="invalid_provider_usage",
        ),
    )

    diagnostics = _failed_receipt_diagnostics((receipt,), "answer_mismatch")
    recorded: list[tuple[str, object]] = []

    def record_in_memory(name: str, value: object) -> None:
        recorded.append((name, value))

    compact_summary = _record_junit_receipt_summary(record_in_memory, (receipt,), "answer_mismatch")

    assert "scenario=search-01,representation=json,tool=brain_search,shape=search" in diagnostics
    assert "scenario=search-01,representation=toon,tool=brain_search,shape=search" in diagnostics
    assert "model=missing,input_tokens=missing" in diagnostics
    assert "utf8_bytes" not in diagnostics
    assert "payload" not in diagnostics
    assert compact_summary == diagnostics
    assert recorded == [("toon_receipts", diagnostics), ("toon_no_promotion", "answer_mismatch")]


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("TOON_EVAL_LIVE") != "1", reason="TOON_EVAL_LIVE=1 is required; no provider calls were made"
)
async def test_live_toon_evaluation_uses_registered_openai_chat_adapter(
    tmp_path: Path,
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    record_testsuite_property: Callable[[str, object], None],
) -> None:
    """Run 24 paired calls only after the explicit operator/corpus gates succeed."""
    _require_live_operator_evidence()
    scenarios = await capture_authorized_tool_scenarios(tmp_path, brain_grpc_addr, token_builder, monkeypatch)
    gateway = _RegisteredOpenAIGateway(scenarios)
    receipts = await asyncio.to_thread(_evaluate_live_scenarios, scenarios, gateway)
    no_promotion = aggregate_no_promotion(receipts)
    compact_summary = _record_junit_receipt_summary(record_testsuite_property, receipts, no_promotion)
    diagnostics = _failed_receipt_diagnostics(receipts, no_promotion)
    if gateway.calls != 24:
        pytest.fail(f"expected exactly 24 provider calls; got {gateway.calls}\n{diagnostics or compact_summary}")
    if diagnostics:
        pytest.fail(f"TOON feasibility no-promotion={no_promotion or 'quality_failure'}\n{diagnostics}")
