"""Budget hierarchy proof through the standalone classification execution seam."""

from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator, Callable, Coroutine
from contextvars import Context
from dataclasses import dataclass
from types import CoroutineType, SimpleNamespace
from typing import ClassVar, TypeVar

import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.authz.context import VerifiedAuthContext, set_auth_context
from contextunity.core.manifest.router import (
    BudgetConfig,
    ModelPoolConfig,
    RetryPolicy,
    RouterConductorConfig,
)
from contextunity.core.narrowing import as_json_dict
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import ClassificationRequest
from contextunity.core.tokens import ProjectBound

from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config.providers import SubQConfig, TypeSafeConfig
from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry
from contextunity.router.cortex.compiler.platform_tools.classify import (
    ClassifyConfig,
    register_classify_tool,
)
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseClassifier, BaseLLM, BaseModel
from contextunity.router.modules.models.budget import (
    BudgetManager,
    BudgetReservation,
    get_active_budget_manager,
    get_active_budget_reservation,
    reset_active_budget_manager,
    set_active_budget_manager,
)
from contextunity.router.modules.models.classifier.jev import JevClassifier
from contextunity.router.modules.models.classifier.subq import SubQClassifier
from contextunity.router.modules.models.invocation_gateway import (
    InvocationAttempt,
    ModelInvocationContext,
    ModelInvocationGateway,
    SafeModelTelemetryRecord,
)
from contextunity.router.modules.models.pool_executor import (
    ModelPoolCandidate,
    ModelPoolExecutor,
)
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import (
    BillingMode,
    FinalTextEvent,
    ModelBudgetExceededError,
    ModelRateLimitError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextPart,
    UsageStats,
)
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.mixins.execution.types import ProjectConfigMap
from contextunity.router.service.payloads import ExecuteToolPayload

from ..test_execute_tool import (
    RecordingServicerContext,
)
from ..test_execute_tool import (
    cleanup_auth as cleanup_auth,
)
from ..test_execute_tool import (
    project_config as project_config,
)
from ..test_execute_tool import (
    servicer as servicer,
)

pytestmark = pytest.mark.unit

_TaskResultT = TypeVar("_TaskResultT")


def _install_test_platform_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inject configured C0 keys for fake SubQ and TypeSafe provider clients."""
    config = RouterConfig(
        subq=SubQConfig(api_key="test-subq-platform-key"),
        typesafe=TypeSafeConfig(api_key="test-typesafe-platform-key"),
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.get_core_config",
        lambda: config,
    )


@dataclass(slots=True)
class _GraphPolicy:
    max_input_tokens: int
    max_cost_micros: int


@dataclass(slots=True, eq=False, weakref_slot=True)
class _GraphRecorder:
    input_tokens: int = 0
    cost_micros: int = 0

    def control_snapshot(self) -> "_GraphRecorder":
        """Expose the counters read by GraphRun's budget preflight."""
        return self


@dataclass(slots=True)
class _GraphCensor:
    policy: _GraphPolicy
    recorder: _GraphRecorder


class _GraphBudgetLLM(BaseLLM):
    """Return estimated usage through the real graph invocation gateway."""

    def __init__(self) -> None:
        super().__init__(provider="openai", model_name="gpt-6-luna")
        self.calls = 0

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.calls += 1
        cost_micros = self.estimate_cost(request)
        return ModelResponse(
            text="ok",
            raw_provider=self.provider_info,
            usage=UsageStats(
                cost_micros=cost_micros,
                total_cost=cost_micros / 1_000_000,
            ),
        )

    def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request

        async def events() -> AsyncIterator[ModelStreamEvent]:
            yield FinalTextEvent(text="unused")

        return events()


class _CancellationResistantBudgetLLM(_GraphBudgetLLM):
    """Hold a started provider operation until concurrent cleanup finishes."""

    def __init__(self) -> None:
        super().__init__()
        self.cancellation_seen = asyncio.Event()
        self.allow_cancellation_exit = asyncio.Event()
        self.provider_finished = asyncio.Event()

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        """Wait for cancellation, then hold the provider task until released."""
        self.calls += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancellation_seen.set()
            while not self.allow_cancellation_exit.is_set():
                try:
                    await self.allow_cancellation_exit.wait()
                except asyncio.CancelledError:
                    continue
            raise
        finally:
            self.provider_finished.set()
        cost_micros = self.estimate_cost(request)
        return ModelResponse(
            text="ok",
            raw_provider=self.provider_info,
            usage=UsageStats(
                cost_micros=cost_micros,
                total_cost=cost_micros / 1_000_000,
            ),
        )


@dataclass(slots=True)
class _GraphBudgetObserver:
    recorder: _GraphRecorder

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        _ = attempt, request

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        _ = record
        if response.usage is not None:
            self.recorder.input_tokens += response.usage.input_tokens or 0
            if response.usage.cost_micros is not None:
                self.recorder.cost_micros += response.usage.cost_micros

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        _ = record


@dataclass(slots=True)
class _ToolBoundBudgetAdapter:
    calls: int = 0

    @property
    def model_key(self) -> str:
        return "openai/gpt-6-luna"

    @property
    def provider_info(self) -> ProviderInfo:
        return ProviderInfo(
            provider="openai",
            model_name="gpt-6-luna",
            model_key=self.model_key,
        )

    def input_texts(self) -> tuple[str, ...]:
        return ("bound model budget probe",)

    def input_policy_keys(self) -> tuple[str, ...]:
        return ()

    def capture_request(self, *, guidance: str | None) -> ModelRequest:
        return ModelRequest(
            parts=[TextPart(text="bound model budget probe")],
            system=guidance,
        )

    async def invoke_model_response(self, *, guidance: str | None) -> ModelResponse:
        self.calls += 1
        _ = guidance
        return ModelResponse(
            text="ok",
            raw_provider=self.provider_info,
            usage=UsageStats(input_tokens=4, output_tokens=2, cost_micros=3),
        )


def test_budget_schema_is_typed_and_rejects_unsafe_values() -> None:
    """Manifest budget blocks accept integer USD micros and reject coercion or extra keys."""
    value = {"max_cost_micros": 12, "currency": "USD"}
    assert BudgetConfig.model_validate(value).max_cost_micros == 12
    budget = BudgetConfig(max_cost_micros=12, currency="USD")
    assert RouterConductorConfig.model_validate({"budget": value}).budget == budget
    pool = ModelPoolConfig.model_validate(
        {"models": [{"name": "subq/classifier"}], "budget": value}
    )
    assert pool.budget == budget

    invalid_values: tuple[object, ...] = (
        {"max_cost_micros": True, "currency": "USD"},
        {"max_cost_micros": 1.5, "currency": "USD"},
        {"max_cost_micros": -1, "currency": "USD"},
        {"max_cost_micros": 1, "currency": "EUR"},
        {"max_cost_micros": 1, "currency": "USD", "budget_usd": 1},
    )
    for invalid in invalid_values:
        with pytest.raises(ValueError):
            BudgetConfig.model_validate(invalid)


@pytest.mark.asyncio
async def test_budget_manager_reservations_are_atomic_and_reconciled() -> None:
    """Concurrent reservations enforce the exact boundary and unknown spend stays charged."""
    manager = BudgetManager(10)
    outcomes = await asyncio.gather(
        manager.reserve(6),
        manager.reserve(6),
        return_exceptions=True,
    )
    reservations = [item for item in outcomes if isinstance(item, BudgetReservation)]
    errors = [item for item in outcomes if isinstance(item, ModelBudgetExceededError)]
    assert len(reservations) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], ModelBudgetExceededError)
    reservation = reservations[0]
    assert manager.reserved_micros == 6
    await reservation.settle(None, provider_started=True)
    assert manager.spent_micros == 6
    assert manager.reserved_micros == 0

    exact_boundary = await manager.reserve(4)
    await exact_boundary.settle(4, provider_started=True)
    assert manager.spent_micros == 10
    with pytest.raises(ModelBudgetExceededError):
        await manager.reserve(1)


@pytest.mark.asyncio
async def test_budget_manager_releases_only_before_provider_io() -> None:
    """Unused reservations return capacity, while started attempts charge estimates."""
    manager = BudgetManager(10)
    reservation = await manager.reserve(7)
    await reservation.release()
    assert manager.spent_micros == 0
    assert manager.remaining_micros == 10

    started = await manager.reserve(7)
    await started.settle(None, provider_started=True)
    assert manager.spent_micros == 7
    assert manager.remaining_micros == 3


@pytest.mark.asyncio
async def test_nested_budget_reservations_reconcile_every_parent_scope() -> None:
    """Invocation reservations charge run and pool ledgers and release parent holds on denial."""
    run = BudgetManager(10)
    pool = BudgetManager(8, parent=run)
    invocation = BudgetManager(6, parent=pool)

    settled = await invocation.reserve(5)
    await settled.settle(3, provider_started=True)
    assert invocation.spent_micros == 3
    assert pool.spent_micros == 3
    assert run.spent_micros == 3

    limited_invocation = BudgetManager(2, parent=pool)
    with pytest.raises(ModelBudgetExceededError):
        await limited_invocation.reserve(3)
    assert limited_invocation.reserved_micros == 0
    assert pool.reserved_micros == 0
    assert run.reserved_micros == 0

    unknown = await limited_invocation.reserve(2)
    await unknown.settle(None, provider_started=True)
    assert limited_invocation.spent_micros == 2
    assert pool.spent_micros == 5
    assert run.spent_micros == 5


@pytest.mark.asyncio
async def test_budget_context_resets_between_execution_scopes() -> None:
    """A completed execution's ledger is not carried into the next context."""
    first = BudgetManager(5)
    first_token = set_active_budget_manager(first)
    try:
        reservation = await first.reserve(5)
        await reservation.settle(5, provider_started=True)
        assert get_active_budget_manager() is first
        assert first.spent_micros == 5
    finally:
        reset_active_budget_manager(first_token)

    assert get_active_budget_manager() is None
    second = BudgetManager(5)
    second_token = set_active_budget_manager(second)
    try:
        reservation = await second.reserve(5)
        await reservation.settle(5, provider_started=True)
        assert second.spent_micros == 5
    finally:
        reset_active_budget_manager(second_token)


@pytest.mark.asyncio
async def test_parallel_budget_rejects_candidate_sum_before_any_provider_call() -> None:
    """Parallel pools atomically preflight all candidate estimates before dispatch."""
    run_manager = BudgetManager(10)
    pool_manager = BudgetManager(10, parent=run_manager)
    invocation_manager = BudgetManager(None, parent=pool_manager)
    candidates = (
        ModelPoolCandidate("first", BaseModel(provider="local", model_name="first")),
        ModelPoolCandidate("second", BaseModel(provider="local", model_name="second")),
    )
    provider_calls = 0

    async def invoke(candidate: ModelPoolCandidate) -> str:
        nonlocal provider_calls
        provider_calls += 1
        return candidate.candidate_id

    with pytest.raises(ModelBudgetExceededError):
        await ModelPoolExecutor().execute(
            candidates,
            strategy="parallel",
            retry_policy=RetryPolicy(max_attempts=1),
            operation=invoke,
            budget_manager=invocation_manager,
            estimate_cost=lambda _candidate: 6,
        )

    assert provider_calls == 0
    for manager in (invocation_manager, pool_manager, run_manager):
        assert manager.reserved_micros == 0
        assert manager.spent_micros == 0


@pytest.mark.asyncio
async def test_first_win_retains_unknown_cancelled_loser_estimate() -> None:
    """A cancelled provider loser remains charged when its spend cannot be measured."""
    run_manager = BudgetManager(12)
    pool_manager = BudgetManager(12, parent=run_manager)
    invocation_manager = BudgetManager(12, parent=pool_manager)
    slow = ModelPoolCandidate("slow", BaseModel(provider="local", model_name="slow"))
    winner = ModelPoolCandidate("winner", BaseModel(provider="local", model_name="winner"))
    both_started = asyncio.Event()
    started: set[str] = set()

    async def invoke(candidate: ModelPoolCandidate) -> str:
        reservation = get_active_budget_reservation()
        assert reservation is not None
        reservation.mark_provider_started()
        started.add(candidate.candidate_id)
        if len(started) == 2:
            both_started.set()
        if candidate is slow:
            await asyncio.Event().wait()
            return "unreachable"
        await both_started.wait()
        await reservation.settle(5)
        return "winner"

    result = await ModelPoolExecutor().execute(
        (slow, winner),
        strategy="first_win",
        retry_policy=RetryPolicy(max_attempts=1),
        operation=invoke,
        budget_manager=invocation_manager,
        estimate_cost=lambda _candidate: 6,
    )

    assert result == "winner"
    for manager in (invocation_manager, pool_manager, run_manager):
        assert manager.spent_micros == 11
        assert manager.reserved_micros == 0


@pytest.mark.asyncio
async def test_parallel_releases_prestart_cancelled_attempts_through_parent_chain() -> None:
    """Parallel pre-start cancellation releases unused retries through parent ledgers."""
    candidates = (
        ModelPoolCandidate("first", _GraphBudgetLLM()),
        ModelPoolCandidate("second", _GraphBudgetLLM()),
    )
    request = ModelRequest(
        parts=[TextPart(text="pre-start reservation cancellation")],
        max_output_tokens=128,
    )
    estimated_cost = candidates[0].model.estimate_cost(request)
    limit = estimated_cost * 6
    run_budget = BudgetManager(limit)
    pool_budget = BudgetManager(limit, parent=run_budget)
    invocation_budget = BudgetManager(None, parent=pool_budget)
    gateway = ModelInvocationGateway(AgenticGuidancePolicy(default_agentic_guidance_release()))
    provider_calls = 0

    async def invoke(candidate: ModelPoolCandidate) -> str:
        nonlocal provider_calls
        assert isinstance(candidate.model, BaseLLM)
        provider_calls += 1
        result = await gateway.generate(
            candidate.model,
            request,
            context=ModelInvocationContext.platform_review_content(),
            retry_policy=RetryPolicy(max_attempts=1),
        )
        return result.response.text

    loop = asyncio.get_running_loop()
    original_factory = loop.get_task_factory()
    cancelled_before_start: set[str] = set()

    def cancel_unstarted_candidate(
        active_loop: asyncio.AbstractEventLoop,
        coroutine: Coroutine[object, object, _TaskResultT],
        context: Context | None = None,
    ) -> asyncio.Task[_TaskResultT]:
        """Cancel one executor candidate synchronously before its first step."""
        task: asyncio.Task[_TaskResultT] = asyncio.Task(
            coroutine,
            loop=active_loop,
            context=context,
        )
        if isinstance(coroutine, CoroutineType):
            frame = coroutine.cr_frame
            if frame is not None and frame.f_code.co_name == "_try_candidate":
                candidate_value = frame.f_locals.get("candidate")
                if isinstance(candidate_value, ModelPoolCandidate):
                    if candidate_value.candidate_id == "second":
                        cancelled_before_start.add(candidate_value.candidate_id)
                        task.cancel()
        return task

    loop.set_task_factory(cancel_unstarted_candidate)
    try:
        with pytest.raises(asyncio.CancelledError):
            await ModelPoolExecutor().execute(
                candidates,
                strategy="parallel",
                retry_policy=RetryPolicy(max_attempts=2, backoff="none"),
                operation=invoke,
                budget_manager=invocation_budget,
                estimate_cost=lambda candidate: candidate.model.estimate_cost(request),
            )
    finally:
        loop.set_task_factory(original_factory)

    assert cancelled_before_start == {"second"}
    assert provider_calls == 1
    assert invocation_budget.spent_micros == estimated_cost
    assert pool_budget.spent_micros == estimated_cost
    assert run_budget.spent_micros == estimated_cost
    for manager in (invocation_budget, pool_budget, run_budget):
        assert manager.reserved_micros == 0

    # A fresh invocation child uses the same GraphRun/pool parent ledgers.
    next_invocation = BudgetManager(None, parent=pool_budget)
    retry_result = await ModelPoolExecutor().execute(
        candidates,
        strategy="parallel",
        retry_policy=RetryPolicy(max_attempts=2, backoff="none"),
        operation=invoke,
        budget_manager=next_invocation,
        estimate_cost=lambda candidate: candidate.model.estimate_cost(request),
    )
    assert isinstance(retry_result, dict)
    assert set(retry_result) == {"first", "second"}
    assert provider_calls >= 2
    for manager in (next_invocation, pool_budget, run_budget):
        assert manager.reserved_micros == 0


@pytest.mark.asyncio
async def test_parallel_drain_survives_repeated_cancellation_and_keeps_unknown_spend() -> None:
    """Repeated cancellation cannot interrupt drain or refund a started attempt."""
    blocking_model = _CancellationResistantBudgetLLM()
    candidates = (
        ModelPoolCandidate("first", blocking_model),
        ModelPoolCandidate("second", _GraphBudgetLLM()),
    )
    request = ModelRequest(
        parts=[TextPart(text="repeated cleanup cancellation")],
        max_output_tokens=128,
    )
    estimated_cost = blocking_model.estimate_cost(request)
    run_budget = BudgetManager(estimated_cost * 2)
    pool_budget = BudgetManager(estimated_cost * 2, parent=run_budget)
    invocation_budget = BudgetManager(None, parent=pool_budget)
    gateway = ModelInvocationGateway(AgenticGuidancePolicy(default_agentic_guidance_release()))

    async def invoke(candidate: ModelPoolCandidate) -> str:
        assert isinstance(candidate.model, BaseLLM)
        result = await gateway.generate(
            candidate.model,
            request,
            context=ModelInvocationContext.platform_review_content(),
            retry_policy=RetryPolicy(max_attempts=1),
        )
        return result.response.text

    loop = asyncio.get_running_loop()
    original_factory = loop.get_task_factory()

    def cancel_unstarted_candidate(
        active_loop: asyncio.AbstractEventLoop,
        coroutine: Coroutine[object, object, _TaskResultT],
        context: Context | None = None,
    ) -> asyncio.Task[_TaskResultT]:
        """Cancel the second executor candidate before its first coroutine step."""
        task: asyncio.Task[_TaskResultT] = asyncio.Task(
            coroutine,
            loop=active_loop,
            context=context,
        )
        if isinstance(coroutine, CoroutineType):
            frame = coroutine.cr_frame
            if frame is not None and frame.f_code.co_name == "_try_candidate":
                candidate_value = frame.f_locals.get("candidate")
                if isinstance(candidate_value, ModelPoolCandidate):
                    if candidate_value.candidate_id == "second":
                        task.cancel()
        return task

    loop.set_task_factory(cancel_unstarted_candidate)
    execute_task = asyncio.create_task(
        ModelPoolExecutor().execute(
            candidates,
            strategy="parallel",
            retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
            operation=invoke,
            budget_manager=invocation_budget,
            estimate_cost=lambda candidate: candidate.model.estimate_cost(request),
        )
    )
    try:
        await asyncio.wait_for(blocking_model.cancellation_seen.wait(), timeout=1)
        execute_task.cancel()
        execute_task.cancel()
        await asyncio.sleep(0)
        assert not execute_task.done()
        blocking_model.allow_cancellation_exit.set()
        with pytest.raises(asyncio.CancelledError):
            await execute_task
    finally:
        loop.set_task_factory(original_factory)
        blocking_model.allow_cancellation_exit.set()
        if not execute_task.done():
            execute_task.cancel()
            await asyncio.gather(execute_task, return_exceptions=True)

    assert blocking_model.calls == 1
    assert blocking_model.provider_finished.is_set()
    assert invocation_budget.spent_micros == estimated_cost
    assert pool_budget.spent_micros == estimated_cost
    assert run_budget.spent_micros == estimated_cost
    for manager in (invocation_budget, pool_budget, run_budget):
        assert manager.reserved_micros == 0


@pytest.mark.asyncio
async def test_first_win_budget_sums_candidates_before_provider_io() -> None:
    """First-win reserves the worst-case candidate sum and accepts its exact ceiling."""
    first = ModelPoolCandidate("first", BaseModel(provider="local", model_name="first"))
    second = ModelPoolCandidate("second", BaseModel(provider="local", model_name="second"))
    candidates = (first, second)
    provider_calls = 0

    async def invoke(candidate: ModelPoolCandidate) -> str:
        nonlocal provider_calls
        provider_calls += 1
        reservation = get_active_budget_reservation()
        assert reservation is not None
        reservation.mark_provider_started()
        await reservation.settle(6)
        return candidate.candidate_id

    for limit, should_succeed in ((11, False), (12, True)):
        provider_calls = 0
        run_budget = BudgetManager(limit)
        pool_budget = BudgetManager(limit, parent=run_budget)
        invocation_budget = BudgetManager(None, parent=pool_budget)
        executor = ModelPoolExecutor()
        if should_succeed:
            result = await executor.execute(
                candidates,
                strategy="first_win",
                retry_policy=RetryPolicy(max_attempts=1),
                operation=invoke,
                budget_manager=invocation_budget,
                estimate_cost=lambda _candidate: 6,
            )
            assert result in {"first", "second"}
            assert provider_calls >= 1
            assert run_budget.spent_micros <= limit
        else:
            with pytest.raises(ModelBudgetExceededError):
                await executor.execute(
                    candidates,
                    strategy="first_win",
                    retry_policy=RetryPolicy(max_attempts=1),
                    operation=invoke,
                    budget_manager=invocation_budget,
                    estimate_cost=lambda _candidate: 6,
                )
            assert provider_calls == 0
            assert run_budget.spent_micros == 0
        for manager in (invocation_budget, pool_budget, run_budget):
            assert manager.reserved_micros == 0


@pytest.mark.asyncio
async def test_graph_first_win_retries_after_prestart_cancelled_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Graph classification reconciles holds and isolates a fresh same-tenant run."""
    _install_test_platform_credentials(monkeypatch)
    request_data = {
        "subject": "A camping stove",
        "instructions": "Choose the matching item.",
        "options": [{"option_id": "opt-1", "description": "Camping stove"}],
    }
    classification_request = ClassificationRequest.model_validate(request_data)
    budget_request = ModelRequest(
        parts=[TextPart(text=classification_request.model_dump_json())],
    )
    first = SubQClassifier(RouterConfig(), api_key="[REDACTED:API key param]")
    second = JevClassifier(RouterConfig(), api_key="[REDACTED:API key param]")
    estimated_cost = first.estimate_cost(budget_request)
    run_limit = estimated_cost * 10
    pool_limit = estimated_cost * 10
    provider_calls = {"first": 0, "second": 0}
    candidate_estimates: dict[str, int] = {}
    invocation_managers: list[BudgetManager] = []
    for model_key, model in (
        ("subq/classifier", first),
        ("jev/classifier", second),
    ):
        estimate = model.estimate_cost

        def record_estimate(
            request: ModelRequest,
            *,
            candidate_key: str = model_key,
            estimate_cost: Callable[[ModelRequest], int] = estimate,
        ) -> int:
            cost = estimate_cost(request)
            candidate_estimates[candidate_key] = cost
            active_manager = get_active_budget_manager()
            if active_manager is not None and active_manager not in invocation_managers:
                invocation_managers.append(active_manager)
            return cost

        monkeypatch.setattr(model, "estimate_cost", record_estimate)

    def provider_post(candidate_id: str) -> Callable[[bytes], Coroutine[object, object, bytes]]:
        async def post(_body: bytes) -> bytes:
            provider_calls[candidate_id] += 1
            response_model = b"subq-snap-preview" if candidate_id == "first" else b"jev-1.13.0"
            return (
                b'{"model":"' + response_model + b'","answers":{"classification":'
                b'{"type":"choice","choice":"opt-1","probabilities":'
                b'{"opt-1":0.9,"__no_match__":0.1},"confidence":0.9}},'
                b'"usage":{"input_tokens":20,"output_tokens":0}}'
            )

        return post

    monkeypatch.setattr(first, "_post", provider_post("first"))
    monkeypatch.setattr(second, "_post", provider_post("second"))

    conductor_budget_config = {"max_cost_micros": run_limit, "currency": "USD"}
    pool_budget_config = {"max_cost_micros": pool_limit, "currency": "USD"}

    def candidates(model_key: str, *_args: object, **_kwargs: object) -> tuple[BaseClassifier, ...]:
        models = {
            "subq/classifier": first,
            "jev/classifier": second,
        }
        return (models[model_key],)

    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.model_registry.create_classification_candidates",
        candidates,
    )
    project_config = {
        "router": {
            "config": {
                "conductor": {"budget": conductor_budget_config},
                "model_pools": {
                    "shared": {
                        "type": "classifier",
                        "strategy": "first_win",
                        "models": [
                            {"name": "subq/classifier"},
                            {"name": "jev/classifier"},
                        ],
                        "budget": pool_budget_config,
                    }
                },
            },
            "tools": {
                "graph-classifier": {
                    "tool": "platform:classify",
                    "pool": "shared",
                    "config": {"instructions": "Choose the matching item."},
                }
            },
        }
    }

    def classification_state() -> GraphState:
        graph_token = ContextToken(
            token_id="graph-budget-prestart-cancel",
            allowed_tenants=("tenant-budget-prestart",),
            permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
            project_binding=ProjectBound("tenant-budget-prestart"),
        )
        return require_graph_state(
            {
                "__token__": graph_token,
                "metadata": {
                    "tenant_id": "tenant-budget-prestart",
                    "tool_id": "graph-classifier",
                    "project_config": project_config,
                },
                "dynamic": {"classification_request": request_data},
            }
        )

    recorder = _GraphRecorder()
    active_censor = _GraphCensor(
        _GraphPolicy(
            max_input_tokens=1_000_000,
            max_cost_micros=run_limit * 10,
        ),
        recorder,
    )
    monkeypatch.setattr(
        "contextunity.router.service.mixins.execution.runtime_evidence_setup.get_active_router_censor",
        lambda: active_censor,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    classification_executor = registry.get("classify").executor

    loop = asyncio.get_running_loop()
    original_factory = loop.get_task_factory()
    cancelled_before_start: set[str] = set()

    def cancel_unstarted_candidate(
        active_loop: asyncio.AbstractEventLoop,
        coroutine: Coroutine[object, object, _TaskResultT],
        context: Context | None = None,
    ) -> asyncio.Task[_TaskResultT]:
        """Cancel one compiled classify candidate before its coroutine starts."""
        task: asyncio.Task[_TaskResultT] = asyncio.Task(
            coroutine,
            loop=active_loop,
            context=context,
        )
        if isinstance(coroutine, CoroutineType):
            frame = coroutine.cr_frame
            if frame is not None and frame.f_code.co_name == "_try_candidate":
                candidate_value = frame.f_locals.get("candidate")
                if isinstance(candidate_value, ModelPoolCandidate):
                    if candidate_value.candidate_id == "jev/classifier":
                        cancelled_before_start.add(candidate_value.candidate_id)
                        task.cancel()
        return task

    loop.set_task_factory(cancel_unstarted_candidate)
    try:
        with pytest.raises(asyncio.CancelledError):
            await classification_executor(
                classification_state(),
                ClassifyConfig(),
            )
    finally:
        loop.set_task_factory(original_factory)

    assert cancelled_before_start == {"jev/classifier"}
    assert provider_calls["second"] == 0
    assert provider_calls["first"] == 1
    assert len(invocation_managers) == 1
    original_invocation_budget = invocation_managers[0]
    actual_usage = UsageStats(input_tokens=20, output_tokens=0, total_tokens=20).estimate_cost(
        first.budget_model_key
    )
    assert actual_usage.total_cost is not None
    actual_cost_micros = math.ceil(actual_usage.total_cost * 1_000_000)
    assert original_invocation_budget.spent_micros == actual_cost_micros
    assert original_invocation_budget.reserved_micros == 0
    before_retry_calls = sum(provider_calls.values())
    await classification_executor(classification_state(), ClassifyConfig())
    assert sum(provider_calls.values()) > before_retry_calls
    assert original_invocation_budget.reserved_micros == 0
    assert recorder.cost_micros <= run_limit

    same_run_spent = sum(manager.spent_micros for manager in invocation_managers)
    assert same_run_spent > 0
    conductor_budget_config["max_cost_micros"] = same_run_spent
    pool_budget_config["max_cost_micros"] = same_run_spent
    calls_before_same_run_denial = sum(provider_calls.values())
    with pytest.raises(ModelBudgetExceededError):
        await classification_executor(classification_state(), ClassifyConfig())
    assert sum(provider_calls.values()) == calls_before_same_run_denial
    assert all(manager.reserved_micros == 0 for manager in invocation_managers)

    # Restoring the configured limits cannot widen the exhausted old GraphRun.
    conductor_budget_config["max_cost_micros"] = run_limit
    pool_budget_config["max_cost_micros"] = pool_limit
    previous_invocation_count = len(invocation_managers)
    active_censor.recorder = _GraphRecorder()
    before_fresh_run_calls = sum(provider_calls.values())
    await classification_executor(classification_state(), ClassifyConfig())
    assert sum(provider_calls.values()) > before_fresh_run_calls
    assert len(invocation_managers) == previous_invocation_count + 1
    fresh_invocation_budget = invocation_managers[-1]
    assert fresh_invocation_budget is not original_invocation_budget
    assert fresh_invocation_budget.spent_micros > 0
    assert fresh_invocation_budget.reserved_micros == 0


@pytest.mark.asyncio
async def test_fallback_retry_uses_residual_after_unknown_failure_and_actual_settlement() -> None:
    """Fallback reserves each retry from residual capacity and settles actual success."""
    run_manager = BudgetManager(12)
    pool_manager = BudgetManager(12, parent=run_manager)
    invocation_manager = BudgetManager(None, parent=pool_manager)
    candidate = ModelPoolCandidate("local/retry", BaseModel(provider="local", model_name="retry"))
    attempts = 0

    async def invoke(_candidate: ModelPoolCandidate) -> str:
        nonlocal attempts
        attempts += 1
        reservation = get_active_budget_reservation()
        assert reservation is not None
        reservation.mark_provider_started()
        if attempts == 1:
            raise ModelRateLimitError("temporary provider failure")
        await reservation.settle(4)
        return "recovered"

    result = await ModelPoolExecutor().execute(
        (candidate,),
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=2, backoff="none"),
        operation=invoke,
        budget_manager=invocation_manager,
        estimate_cost=lambda _candidate: 6,
    )

    assert result == "recovered"
    assert attempts == 2
    for manager in (invocation_manager, pool_manager, run_manager):
        assert manager.spent_micros == 10
    assert pool_manager.remaining_micros == 2
    assert run_manager.remaining_micros == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("request_limit", "provider_config", "expected_limit"),
    [
        (17, {"max_tokens": 29}, 17),
        (None, {"max_completion_tokens": 23}, 23),
    ],
)
async def test_openai_forwards_preflight_output_limit_to_sdk(
    monkeypatch: pytest.MonkeyPatch,
    request_limit: int | None,
    provider_config: dict[str, object],
    expected_limit: int,
) -> None:
    """OpenAI SDK calls carry the request/provider output limit used by preflight."""
    calls: list[dict[str, object]] = []

    class RecordingCompletions:
        async def create(self, **kwargs: object) -> object:
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="ok"),
                        finish_reason="stop",
                    )
                ],
                model="gpt-6-luna",
                usage=None,
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=RecordingCompletions()))

    def load_test_client(**_kwargs: object) -> object:
        return client

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.openai.load_async_openai_client",
        load_test_client,
    )
    model = model_registry.create_llm("openai/gpt-6-luna", config=RouterConfig())
    request = ModelRequest(
        parts=[TextPart(text="budgeted OpenAI request")],
        max_output_tokens=request_limit,
        provider_config=provider_config,
    )

    assert model.estimate_cost(request) > 0
    await model.generate(request, retry_policy=RetryPolicy(max_attempts=1))

    assert len(calls) == 1
    assert calls[0].get("max_tokens") == expected_limit
    assert "max_completion_tokens" not in calls[0]


@pytest.mark.asyncio
async def test_graph_and_standalone_preflight_use_the_same_cost_and_run_lifetime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GraphRun and ExecuteTool use the same estimate and cumulative execution ceiling."""
    request = ModelRequest(parts=[TextPart(text="shared budget boundary")])
    model = _GraphBudgetLLM()
    estimate = model.estimate_cost(request)
    manager = BudgetManager(estimate)
    first = await manager.reserve(estimate)
    await first.settle(estimate, provider_started=True)
    assert manager.spent_micros == estimate

    recorder = _GraphRecorder()
    censor = _GraphCensor(
        _GraphPolicy(max_input_tokens=1_000_000, max_cost_micros=estimate * 2), recorder
    )
    monkeypatch.setattr(
        "contextunity.router.service.mixins.execution.runtime_evidence_setup.get_active_router_censor",
        lambda: censor,
    )
    gateway = ModelInvocationGateway(
        AgenticGuidancePolicy(default_agentic_guidance_release()),
        _GraphBudgetObserver(recorder),
    )
    for _ in range(2):
        await gateway.generate(
            model,
            request,
            context=ModelInvocationContext.platform_review_content(),
            retry_policy=RetryPolicy(max_attempts=1),
        )
    assert model.calls == 2
    assert recorder.cost_micros == estimate * 2

    with pytest.raises(ModelBudgetExceededError):
        await gateway.generate(
            model,
            request,
            context=ModelInvocationContext.platform_review_content(),
            retry_policy=RetryPolicy(max_attempts=1),
        )
    assert model.calls == 2

    fresh_censor = _GraphCensor(
        _GraphPolicy(max_input_tokens=1_000_000, max_cost_micros=estimate),
        _GraphRecorder(),
    )
    monkeypatch.setattr(
        "contextunity.router.service.mixins.execution.runtime_evidence_setup.get_active_router_censor",
        lambda: fresh_censor,
    )
    fresh_model = _GraphBudgetLLM()
    fresh_gateway = ModelInvocationGateway(
        AgenticGuidancePolicy(default_agentic_guidance_release()),
        _GraphBudgetObserver(fresh_censor.recorder),
    )
    await fresh_gateway.generate(
        fresh_model,
        request,
        context=ModelInvocationContext.platform_review_content(),
        retry_policy=RetryPolicy(max_attempts=1),
    )
    assert fresh_model.calls == 1
    assert fresh_censor.recorder.cost_micros == estimate


@pytest.mark.asyncio
@pytest.mark.parametrize("budget_scope", ["project", "pool"])
async def test_graph_classify_shares_project_and_named_pool_budgets_per_run(
    monkeypatch: pytest.MonkeyPatch,
    budget_scope: str,
) -> None:
    """Real graph classification shares typed run/pool ledgers and isolates new tenants."""
    _install_test_platform_credentials(monkeypatch)
    request_data = {
        "subject": "A camping stove",
        "instructions": "Choose the matching item.",
        "options": [{"option_id": "opt-1", "description": "Camping stove"}],
    }
    classification_request = ClassificationRequest.model_validate(request_data)
    budget_request = ModelRequest(
        parts=[TextPart(text=classification_request.model_dump_json())],
    )
    classifier = SubQClassifier(RouterConfig(), api_key="[REDACTED:API key param]")
    estimated_cost = classifier.estimate_cost(budget_request)
    actual_usage = UsageStats(input_tokens=20, output_tokens=0).estimate_cost("subq/classifier")
    assert actual_usage.total_cost is not None
    settled_cost = math.ceil(actual_usage.total_cost * 1_000_000)
    cumulative_limit = settled_cost + estimated_cost - 1
    assert cumulative_limit >= settled_cost

    provider_calls = 0

    async def post(_body: bytes) -> bytes:
        nonlocal provider_calls
        provider_calls += 1
        return (
            b'{"model":"subq-snap-preview","answers":{"classification":'
            b'{"type":"choice","choice":"opt-1","probabilities":'
            b'{"opt-1":0.9,"__no_match__":0.1},"confidence":0.9}},'
            b'"usage":{"input_tokens":20,"output_tokens":0}}'
        )

    def candidates(*_args: object, **_kwargs: object) -> tuple[BaseClassifier, ...]:
        return (classifier,)

    monkeypatch.setattr(classifier, "_post", post)
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.model_registry.create_classification_candidates",
        candidates,
    )
    project_budget = (
        cumulative_limit
        if budget_scope == "project"
        else max(estimated_cost * 10, cumulative_limit)
    )
    pool_budget = (
        cumulative_limit if budget_scope == "pool" else max(estimated_cost * 10, cumulative_limit)
    )
    project_config = {
        "router": {
            "config": {
                "conductor": {"budget": {"max_cost_micros": project_budget, "currency": "USD"}},
                "model_pools": {
                    "shared": {
                        "type": "classifier",
                        "strategy": "fallback",
                        "models": [{"name": "subq/classifier"}],
                        "budget": {"max_cost_micros": pool_budget, "currency": "USD"},
                    }
                },
            },
            "tools": {
                "graph-classifier": {
                    "tool": "platform:classify",
                    "pool": "shared",
                    "config": {"instructions": "Choose the matching item."},
                }
            },
        }
    }

    def classification_state(tenant_id: str) -> GraphState:
        graph_token = ContextToken(
            token_id=f"graph-budget-{tenant_id}",
            allowed_tenants=(tenant_id,),
            permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
            project_binding=ProjectBound(tenant_id),
        )
        return require_graph_state(
            {
                "__token__": graph_token,
                "metadata": {
                    "tenant_id": tenant_id,
                    "tool_id": "graph-classifier",
                    "project_config": project_config,
                },
                "dynamic": {"classification_request": request_data},
            }
        )

    censor_recorder = _GraphRecorder()
    active_censor = _GraphCensor(
        _GraphPolicy(
            max_input_tokens=1_000_000,
            max_cost_micros=max(estimated_cost * 10, cumulative_limit),
        ),
        censor_recorder,
    )
    monkeypatch.setattr(
        "contextunity.router.service.mixins.execution.runtime_evidence_setup.get_active_router_censor",
        lambda: active_censor,
    )

    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    classification_executor = registry.get("classify").executor

    await classification_executor(classification_state("tenant-budget-a"), ClassifyConfig())
    assert provider_calls == 1
    with pytest.raises(ModelBudgetExceededError):
        await classification_executor(classification_state("tenant-budget-a"), ClassifyConfig())
    assert provider_calls == 1

    active_censor = _GraphCensor(
        _GraphPolicy(
            max_input_tokens=1_000_000,
            max_cost_micros=max(estimated_cost * 10, cumulative_limit),
        ),
        _GraphRecorder(),
    )
    await classification_executor(classification_state("tenant-budget-b"), ClassifyConfig())
    assert provider_calls == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("ceiling", "expected_calls"), [(40_000, 0), (100_000, 1)])
async def test_tool_bound_gateway_enforces_and_settles_active_budget(
    ceiling: int,
    expected_calls: int,
) -> None:
    """Tool-bound provider I/O requires headroom and settles actual usage."""
    adapter = _ToolBoundBudgetAdapter()
    manager = BudgetManager(ceiling)
    token = set_active_budget_manager(manager)
    gateway = ModelInvocationGateway(AgenticGuidancePolicy(default_agentic_guidance_release()))
    try:
        if expected_calls:
            result = await gateway.invoke_tool_bound(
                adapter,
                context=ModelInvocationContext.platform_generation(),
            )
            assert result.response.text == "ok"
            assert manager.spent_micros == 3
        else:
            with pytest.raises(ModelBudgetExceededError):
                await gateway.invoke_tool_bound(
                    adapter,
                    context=ModelInvocationContext.platform_generation(),
                )
            assert manager.spent_micros == 0
        assert adapter.calls == expected_calls
        assert manager.reserved_micros == 0
    finally:
        reset_active_budget_manager(token)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "boundary",
    [
        "caller",
        "declaration",
        "pool",
        "virtual-parent",
        "unbounded",
        "caller-positive",
        "fractional",
    ],
)
async def test_standalone_budget_denies_before_provider_io(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    boundary: str,
) -> None:
    """Every narrower limit prevents provider I/O, including inherited virtual pools."""
    _install_test_platform_credentials(monkeypatch)
    token = ContextToken(
        token_id="budget-proof",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    set_auth_context(
        VerifiedAuthContext.from_token(
            token, "test-token-string", project_binding=token.project_binding
        )
    )
    project_configs: ProjectConfigMap = getattr(servicer, "_project_configs")
    project = project_configs["tenant-test"]
    project["conductor"] = {
        "budget": {
            "max_cost_micros": 0 if boundary == "virtual-parent" else 1_000_000,
            "currency": "USD",
        }
    }
    declaration_config: dict[str, object] = {"instructions": "Choose the matching item."}
    if boundary not in {"unbounded", "fractional"}:
        declaration_config["max_cost_micros"] = 0 if boundary == "declaration" else 1_000_000
    declaration: dict[str, object] = {
        "tool": "platform:classify",
        "model": "subq/classifier",
        "config": declaration_config,
    }
    if boundary == "pool":
        declaration.pop("model")
        declaration["pool"] = "budgeted"
        project["policy"] = {
            "model_pools": {
                "budgeted": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [{"name": "subq/classifier"}],
                    "budget": {"max_cost_micros": 0, "currency": "USD"},
                }
            }
        }
    project["standalone_tools"] = as_json_dict({"budget-proof": declaration})

    classifier = SubQClassifier(RouterConfig(), api_key="test-subq-key")
    provider_calls = 0
    budget_seen = False

    async def post(_body: bytes) -> bytes:
        nonlocal provider_calls, budget_seen
        provider_calls += 1
        budget_seen = get_active_budget_manager() is not None
        return (
            b'{"model":"subq-snap-preview","answers":{"classification":'
            b'{"type":"choice","choice":"opt-1","probabilities":'
            b'{"opt-1":0.9,"__no_match__":0.1},"confidence":0.9}},'
            b'"usage":{"input_tokens":20,"output_tokens":0}}'
        )

    def candidates(*_args: object, **_kwargs: object) -> tuple[BaseClassifier, ...]:
        return (classifier,)

    monkeypatch.setattr(classifier, "_post", post)
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.model_registry.create_classification_candidates",
        candidates,
    )
    payload = ExecuteToolPayload(
        tool_name="budget-proof",
        config=(
            {}
            if boundary == "unbounded"
            else (
                {"max_cost_micros": 0.5}
                if boundary == "fractional"
                else {"max_cost_micros": 0 if boundary == "caller" else 1_000_000}
            )
        ),
        payload={
            "classification_request": {
                "subject": "A camping stove",
                "options": [{"option_id": "opt-1", "description": "Camping stove"}],
            }
        },
    ).model_dump()
    context = RecordingServicerContext()
    await servicer.ExecuteTool(ContextUnit(payload=payload).to_protobuf(contextunit_pb2), context)

    if boundary in {"unbounded", "caller-positive"}:
        assert provider_calls == 1
        assert budget_seen
        assert context.recorded_code is None
    elif boundary == "fractional":
        assert provider_calls == 0
        assert context.recorded_details is not None
        assert "CONFIGURATION_ERROR" in context.recorded_details
    else:
        assert provider_calls == 0
        assert context.recorded_code is not None
        assert "ROUTER_MODEL_BUDGET_EXCEEDED" in (context.recorded_details or "")


class _SubscriptionBudgetLLM(_GraphBudgetLLM):
    """An unpriced subscription model: no catalog entry backs its identity."""

    billing_mode: ClassVar[BillingMode] = "subscription"

    def __init__(self) -> None:
        BaseLLM.__init__(self, provider="claude-cli", model_name="unpriced")
        self.calls = 0

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        usage = UsageStats(input_tokens=1, output_tokens=1, billing_mode="subscription")
        return ModelResponse(text="ok", raw_provider=self.provider_info, usage=usage)


@pytest.mark.asyncio
@pytest.mark.parametrize(("max_input_tokens", "admitted"), [(1_000, True), (10, False)])
async def test_subscription_skips_money_preflight_but_keeps_token_bounds(
    monkeypatch: pytest.MonkeyPatch, max_input_tokens: int, admitted: bool
) -> None:
    """Level 3 money never blocks a subscription call; Level 1 tokens still do."""
    recorder = _GraphRecorder(cost_micros=5)  # GraphRun money is already overspent
    censor = _GraphCensor(
        _GraphPolicy(max_input_tokens=max_input_tokens, max_cost_micros=0), recorder
    )
    monkeypatch.setattr(
        "contextunity.router.service.mixins.execution.runtime_evidence_setup.get_active_router_censor",
        lambda: censor,
    )
    gateway = ModelInvocationGateway(AgenticGuidancePolicy(default_agentic_guidance_release()))
    model = _SubscriptionBudgetLLM()
    manager = BudgetManager(0)
    token = set_active_budget_manager(manager)
    try:
        call = gateway.generate(
            model,
            ModelRequest(parts=[TextPart(text="a bounded prompt")]),
            context=ModelInvocationContext.platform_review_content(),
            retry_policy=RetryPolicy(max_attempts=1),
        )
        if admitted:
            assert (await call).telemetry.cost_micros is None
        else:
            with pytest.raises(ModelBudgetExceededError):
                await call
    finally:
        reset_active_budget_manager(token)
    assert model.calls == int(admitted)
    assert (manager.spent_micros, manager.reserved_micros) == (0, 0)
