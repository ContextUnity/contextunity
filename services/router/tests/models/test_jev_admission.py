"""Paid System One requests obey process and GraphRun hard limits."""

from __future__ import annotations

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config.providers import JevAIConfig
from contextunity.router.cortex.router_censor import GraphRunControlPolicy
from contextunity.router.cortex.router_censor_runtime import RouterCensorRuntime
from contextunity.router.modules.models import runtime_gateway
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.llm import jev_admission, jevai
from contextunity.router.modules.models.llm.jev_admission import (
    MAX_JEV_CALL_COST_MICROS,
    PINNED_JEV_MODEL,
    admit_jev_paid_call,
)
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.runtime_gateway import (
    create_runtime_model_invocation_gateway,
)
from contextunity.router.modules.models.types import ModelError, ModelRequest, TextPart
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder


def _graph_run(max_cost_micros: int) -> RouterCensorRuntime:
    run_id = uuid4()
    trace_id = uuid4()
    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="router",
        project_id="project-a",
        graph_id="project:project-a:graph-a",
        run_id=run_id,
        trace_id=trace_id,
        registration_hash=EvidenceHash("a" * 64),
    )
    recorder = RuntimeRunRecorder(identity, CorrelationContext(run_id=run_id, trace_id=trace_id))
    policy = GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=EvidenceHash("b" * 64),
        verifier_ref="node:verifier",
        max_provider_attempts=4,
        max_node_attempts=4,
        max_graph_cycles=4,
        max_side_effect_attempts=4,
        max_input_tokens=64_000,
        max_output_tokens=8_000,
        max_cost_micros=max_cost_micros,
        max_wall_time_ms=60_000,
        stagnation_window=3,
        low_q_threshold=0.2,
        allowed_actions=frozenset({"continue", "abort_hard"}),
    )
    return RouterCensorRuntime(policy=policy, identity=identity, recorder=recorder)


@pytest.fixture(autouse=True)
def admission_process_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep process-wide operator accounting independent across unit-test cases."""
    monkeypatch.setattr(jev_admission, "_active_requests", 0)
    monkeypatch.setattr(jev_admission, "_process_spend_reserved_micros", 0)
    monkeypatch.setattr(jev_admission, "_run_pending_micros", {})
    monkeypatch.setattr(jev_admission, "_run_uncertain_micros", {})


@pytest.fixture
def admission_runtime(monkeypatch: pytest.MonkeyPatch) -> RouterCensorRuntime:
    runtime = _graph_run(MAX_JEV_CALL_COST_MICROS * 4)
    monkeypatch.setattr(jev_admission, "get_active_graph_run", lambda: runtime)
    return runtime


def _config(
    *,
    concurrency: int = 1,
    process_spend_micros: int = 2_688_000,
) -> JevAIConfig:
    return JevAIConfig(
        enabled=True,
        model_name=PINNED_JEV_MODEL,
        allowed_models=(PINNED_JEV_MODEL,),
        max_concurrent_requests=concurrency,
        max_process_spend_micros=process_spend_micros,
    )


def test_jev_config_defaults_off_and_rejects_alias_or_underquoted_budget() -> None:
    assert JevAIConfig().enabled is False
    assert JevAIConfig().max_process_spend_micros == 0
    with pytest.raises(ValidationError):
        JevAIConfig(model_name="jev-latest", allowed_models=("jev-latest",))
    with pytest.raises(ValidationError):
        JevAIConfig(enabled=True, max_process_spend_micros=MAX_JEV_CALL_COST_MICROS - 1)


@pytest.mark.anyio
async def test_default_off_denies_before_paid_effect(
    admission_runtime: RouterCensorRuntime,
) -> None:
    _ = admission_runtime
    valid_spend_budget_but_disabled = _config().model_copy(update={"enabled": False})
    external_effects: list[str] = []
    with pytest.raises(ModelError) as exc_info:
        async with admit_jev_paid_call(valid_spend_budget_but_disabled):
            external_effects.append("HTTP")

    assert exc_info.value.code == "JEV_PROVIDER_DISABLED"
    assert external_effects == []
    assert jev_admission.get_jev_admission_snapshot().active_requests == 0
    assert jev_admission.get_jev_admission_snapshot().process_spend_reserved_micros == 0


@pytest.mark.anyio
async def test_missing_graph_run_budget_denies_before_external_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(jev_admission, "get_active_graph_run", lambda: None)

    with pytest.raises(ModelError) as exc_info:
        async with admit_jev_paid_call(_config()):
            pytest.fail("paid effect must not run without a GraphRun budget")

    assert exc_info.value.code == "JEV_GRAPH_RUN_BUDGET_REQUIRED"
    assert jev_admission.get_jev_admission_snapshot().active_requests == 0


@pytest.mark.anyio
async def test_graph_pending_reservation_blocks_parallel_over_admission(
    admission_runtime: RouterCensorRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = asyncio.Event()
    release = asyncio.Event()
    config = _config(concurrency=2)
    limited_runtime = _graph_run(MAX_JEV_CALL_COST_MICROS)
    monkeypatch.setattr(jev_admission, "get_active_graph_run", lambda: limited_runtime)
    task = asyncio.create_task(_hold_admission(config, entered, release))
    await entered.wait()

    with pytest.raises(ModelError) as exc_info:
        async with admit_jev_paid_call(config):
            pytest.fail("same GraphRun cannot reserve beyond its remaining cap")

    assert exc_info.value.code == "JEV_GRAPH_RUN_BUDGET_EXHAUSTED"
    release.set()
    await task


async def _hold_admission(
    config: JevAIConfig,
    entered: asyncio.Event,
    release: asyncio.Event,
) -> None:
    async with admit_jev_paid_call(config):
        entered.set()
        await release.wait()


@pytest.mark.anyio
async def test_concurrency_slot_is_released_but_failed_spend_stays_reserved(
    admission_runtime: RouterCensorRuntime,
) -> None:
    _ = admission_runtime
    config = _config(concurrency=1)
    with pytest.raises(RuntimeError, match="provider outcome unknown"):
        async with admit_jev_paid_call(config):
            raise RuntimeError("provider outcome unknown")

    async with admit_jev_paid_call(config):
        assert jev_admission.get_jev_admission_snapshot().active_requests == 1
    snapshot = jev_admission.get_jev_admission_snapshot()
    assert snapshot.active_requests == 0
    assert snapshot.uncertain_by_run


@pytest.mark.anyio
async def test_cancelled_call_releases_concurrency_and_keeps_uncertain_quote(
    admission_runtime: RouterCensorRuntime,
) -> None:
    entered = asyncio.Event()
    task = asyncio.create_task(_hold_admission(_config(), entered, asyncio.Event()))
    await entered.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    snapshot = jev_admission.get_jev_admission_snapshot()
    run_id = admission_runtime.identity.run_id
    assert snapshot.active_requests == 0
    assert snapshot.pending_by_run.get(run_id, 0) == 0
    assert snapshot.uncertain_by_run[run_id] == MAX_JEV_CALL_COST_MICROS
    assert snapshot.process_spend_reserved_micros >= MAX_JEV_CALL_COST_MICROS


def test_concurrency_limit_is_shared_across_threads_and_event_loops(
    admission_runtime: RouterCensorRuntime,
) -> None:
    _ = admission_runtime
    config = _config(concurrency=1)
    entered = threading.Event()
    release = threading.Event()

    def hold() -> None:
        async def run() -> None:
            async with admit_jev_paid_call(config):
                entered.set()
                await asyncio.to_thread(release.wait, 3)

        asyncio.run(run())

    def contend() -> str:
        assert entered.wait(3)

        async def run() -> str:
            with pytest.raises(ModelError) as exc_info:
                async with admit_jev_paid_call(config):
                    pytest.fail("second event loop exceeded process concurrency")
            return exc_info.value.code

        return asyncio.run(run())

    with ThreadPoolExecutor(max_workers=2) as pool:
        holder = pool.submit(hold)
        contender = pool.submit(contend)
        assert contender.result(timeout=5) == "JEV_CONCURRENCY_LIMIT_EXHAUSTED"
        release.set()
        holder.result(timeout=5)


@pytest.mark.anyio
async def test_real_graph_run_and_run_recorder_account_pinned_provider_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The actual GraphRun budget and sole RunRecorder bound the provider call."""
    config = RouterConfig(
        jevai=JevAIConfig(
            api_key="test-system-one-key",
            enabled=True,
            max_concurrent_requests=1,
            max_process_spend_micros=2_688_000,
        )
    )
    run_id = uuid4()
    trace_id = uuid4()
    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="router",
        project_id="project-a",
        graph_id="project:project-a:graph-a",
        run_id=run_id,
        trace_id=trace_id,
        registration_hash=EvidenceHash("a" * 64),
    )
    recorder = RuntimeRunRecorder(identity, CorrelationContext(run_id=run_id, trace_id=trace_id))
    policy = GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=EvidenceHash("b" * 64),
        verifier_ref="node:verifier",
        max_provider_attempts=4,
        max_node_attempts=4,
        max_graph_cycles=4,
        max_side_effect_attempts=4,
        max_input_tokens=64_000,
        max_output_tokens=8_000,
        max_cost_micros=MAX_JEV_CALL_COST_MICROS,
        max_wall_time_ms=60_000,
        stagnation_window=3,
        low_q_threshold=0.2,
        allowed_actions=frozenset({"continue", "abort_hard"}),
    )
    graph_run = RouterCensorRuntime(policy=policy, identity=identity, recorder=recorder)
    monkeypatch.setattr(jev_admission, "get_active_graph_run", lambda: graph_run)

    def reply(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        assert sent["model"] == PINNED_JEV_MODEL
        return httpx.Response(
            200,
            json={
                "model": PINNED_JEV_MODEL,
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-1",
                        "probabilities": {"sku-1": 0.99, "__no_match__": 0.01},
                        "confidence": 0.99,
                    }
                },
                "usage": {"input_tokens": 12, "output_tokens": 4},
            },
        )

    monkeypatch.setattr(
        jevai.httpx,
        "AsyncClient",
        partial(httpx.AsyncClient, transport=httpx.MockTransport(reply)),
    )
    model = model_registry.create_llm("jevai/jev-1.13.0", config=config)
    request = ModelRequest(
        parts=[
            TextPart(
                text=json.dumps(
                    {
                        "instructions": "Choose a matching SKU.",
                        "request": {
                            "subject": "red shirt, medium",
                            "options": [{"option_id": "sku-1", "description": "red shirt size M"}],
                        },
                    }
                )
            )
        ],
        response_format="json_object",
    )
    monkeypatch.setattr(runtime_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(runtime_gateway, "get_active_runtime_evidence_identity", lambda: identity)
    async with admit_jev_paid_call(config.jevai):
        result = await create_runtime_model_invocation_gateway().generate(
            model,
            request,
            context=ModelInvocationContext.platform_classify(),
        )

    assert "sku-1" in result.response.text
    assert recorder.control_snapshot().cost_micros == 1
    snapshot = jev_admission.get_jev_admission_snapshot()
    assert snapshot.pending_by_run.get(run_id, 0) == 0
    assert snapshot.process_spend_reserved_micros >= MAX_JEV_CALL_COST_MICROS


@pytest.mark.anyio
async def test_process_lifetime_spend_cap_denies_the_next_call(
    admission_runtime: RouterCensorRuntime,
) -> None:
    _ = admission_runtime
    existing = jev_admission.get_jev_admission_snapshot().process_spend_reserved_micros
    config = _config(process_spend_micros=existing + MAX_JEV_CALL_COST_MICROS)
    async with admit_jev_paid_call(config):
        pass

    with pytest.raises(ModelError) as exc_info:
        async with admit_jev_paid_call(config):
            pytest.fail("process ceiling counts the worst-case reservation")

    assert exc_info.value.code == "JEV_PROCESS_SPEND_LIMIT_EXHAUSTED"
