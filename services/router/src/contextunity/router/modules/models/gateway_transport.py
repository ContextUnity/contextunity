"""Single-attempt model transport below ``ModelInvocationGateway``.

One attempt is observed, budgeted, dispatched, recorded, and settled here. The
caller supplies the provider call, so this module selects no candidate, runs no
retry or fallback, and calls no provider method itself.
"""

from __future__ import annotations

import asyncio
import math
import threading
import weakref
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextvars import Token
from dataclasses import dataclass, field
from typing import ClassVar, Literal, Protocol, runtime_checkable
from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.faults import UPSTREAM_FAULT, FaultClass, classify_exception
from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from pydantic import BaseModel, ConfigDict, Field

from ...cortex.router_censor import GraphRunControlPolicy
from ..observability.run_recorder_port import RunRecorder
from .base import close_model_stream, estimate_model_request_cost
from .budget import (
    BudgetManager,
    BudgetReservation,
    get_active_budget_manager,
    get_active_budget_reservation,
    minimum_budget_limit,
    reset_active_budget_reservation,
    set_active_budget_reservation,
)
from .provider_usage import provider_usage_schema
from .streaming import ModelStream
from .types import (
    BillingMode,
    ErrorEvent,
    ModelBudgetExceededError,
    ModelError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextPart,
    UsageStats,
)

type InvocationOperation = Literal["generate", "stream", "tool_bound", "classify"]
type InvocationStatus = Literal["succeeded", "failed", "cancelled"]
type InvocationRecordScope = Literal["logical_invocation", "provider_attempt"]

logger = get_contextunit_logger(__name__)

SAFE_TELEMETRY_LABEL = r"^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,255}$"
_SAFE_ERROR_CODE = r"^[A-Za-z][A-Za-z0-9_]{0,63}$"


class InvocationAttempt(BaseModel):
    """One logical invocation and provider-attempt identity pair."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    invocation_id: UUID
    attempt_id: UUID
    parent_attempt_id: UUID | None = None
    operation: InvocationOperation
    model_key: str = Field(pattern=SAFE_TELEMETRY_LABEL)
    prompt_ref: str | None = Field(default=None, pattern=SAFE_TELEMETRY_LABEL)
    prompt_version: str | None = Field(default=None, pattern=SAFE_TELEMETRY_LABEL)
    registration_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    guidance_evidence: AgenticGuidanceEvidence | None = None


class SafeModelTelemetryRecord(BaseModel):
    """Closed, raw-content-free outcome handed to product and exporter adapters.

    Provider identity comes from the selected Router model. Persisted labels
    are bounded identifiers.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    invocation_id: UUID
    attempt_id: UUID
    record_scope: InvocationRecordScope = "provider_attempt"
    operation: InvocationOperation
    status: InvocationStatus
    model_key: str = Field(pattern=SAFE_TELEMETRY_LABEL)
    provider: str = Field(pattern=SAFE_TELEMETRY_LABEL)
    model_name: str = Field(pattern=SAFE_TELEMETRY_LABEL)
    prompt_ref: str | None = Field(default=None, pattern=SAFE_TELEMETRY_LABEL)
    prompt_version: str | None = Field(default=None, pattern=SAFE_TELEMETRY_LABEL)
    registration_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    cost_micros: int | None = Field(ge=0)
    billing_mode: BillingMode = "api"
    error_code: str | None = Field(default=None, pattern=_SAFE_ERROR_CODE)
    fault_class: FaultClass | None = None
    guidance_evidence: AgenticGuidanceEvidence | None = None
    provider_details: ProviderUsageDetails | None = None


@dataclass(frozen=True, slots=True)
class ModelInvocationResult:
    """Provider response plus its separately safe normalized telemetry record."""

    response: ModelResponse
    telemetry: SafeModelTelemetryRecord


@runtime_checkable
class ModelInvocationObserver(Protocol):
    """Compatibility adapter for the current callback consumer.

    ``request`` and ``response`` remain inside this Router adapter boundary.
    Future exporters consume ``SafeModelTelemetryRecord`` only.
    """

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        """Observe a provider attempt before model I/O."""
        ...

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        """Observe a completed provider attempt."""
        ...

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        """Observe a failed or cancelled provider attempt without error text."""
        ...


@runtime_checkable
class RequiredModelInvocationObserver(Protocol):
    """Mark product evidence delivery that must succeed before provider I/O."""

    @property
    def fail_closed(self) -> bool:
        """Return true when observer failure invalidates the invocation."""
        ...


def is_fail_closed_observer(observer: ModelInvocationObserver) -> bool:
    """Return true when this observer's delivery errors must abort the invocation."""
    return isinstance(observer, RequiredModelInvocationObserver) and observer.fail_closed


async def notify_started(
    observer: ModelInvocationObserver,
    attempt: InvocationAttempt,
    request: ModelRequest,
) -> None:
    """Deliver attempt start; raise only for a fail-closed observer."""
    try:
        await observer.on_started(attempt, request)
    except Exception:
        if is_fail_closed_observer(observer):
            raise
        logger.warning("Optional model observer start failed")


async def notify_succeeded(
    observer: ModelInvocationObserver,
    record: SafeModelTelemetryRecord,
    response: ModelResponse,
) -> None:
    """Deliver attempt success; raise only for a fail-closed observer."""
    try:
        await observer.on_succeeded(record, response)
    except Exception:
        if is_fail_closed_observer(observer):
            raise
        logger.warning("Optional model observer completion failed")


async def notify_failed(
    observer: ModelInvocationObserver,
    record: SafeModelTelemetryRecord,
) -> None:
    """Deliver attempt failure; raise only for a fail-closed observer."""
    try:
        await observer.on_failed(record)
    except Exception:
        if is_fail_closed_observer(observer):
            raise
        logger.warning("Optional model observer failure reporting failed")


@dataclass(slots=True)
class _GraphBudgetReservationState:
    """Track estimated usage held by provider attempts that have not settled."""

    input_tokens: int = 0
    cost_micros: int = 0
    run_budget_manager: BudgetManager | None = None
    pool_budget_managers: dict[str, BudgetManager] = field(default_factory=dict)


@dataclass(slots=True)
class _GraphBudgetReservation:
    """Release one atomic preflight reservation after its attempt terminalizes."""

    estimated_usage: UsageStats
    state: _GraphBudgetReservationState | None = None
    input_tokens: int = 0
    cost_micros: int = 0
    _released: bool = False
    _provider_started: bool = False

    @property
    def provider_started(self) -> bool:
        """Return whether the attempt crossed the provider I/O boundary."""
        return self._provider_started

    def mark_provider_started(self) -> None:
        """Record that this graph attempt may incur provider spend."""
        self._provider_started = True

    def release(self, *, retain_spend: bool = False) -> None:
        """Return unused capacity or retain an unknown-spend provider attempt."""
        if self.state is None:
            return
        with _GRAPH_BUDGET_RESERVATION_LOCK:
            if self._released:
                return
            if not retain_spend:
                self.state.input_tokens -= self.input_tokens
                self.state.cost_micros -= self.cost_micros
            self._released = True


_GRAPH_BUDGET_RESERVATION_LOCK = threading.Lock()
_GRAPH_BUDGET_RESERVATIONS: weakref.WeakKeyDictionary[object, _GraphBudgetReservationState] = (
    weakref.WeakKeyDictionary()
)


class GraphBudgetCensor(Protocol):
    """The GraphRun limits and evidence ledger that budget admission reads."""

    @property
    def policy(self) -> GraphRunControlPolicy: ...

    @property
    def recorder(self) -> RunRecorder: ...


def graph_run_budget_manager_for_censor(
    censor: GraphBudgetCensor | None,
    *,
    run_limit_micros: int | None,
    pool_id: str | None,
    pool_limit_micros: int | None,
    invocation_limit_micros: int | None,
) -> BudgetManager | None:
    """Create a per-call ledger backed by shared GraphRun and model-pool ledgers."""
    if censor is None:
        return None
    run_limit = minimum_budget_limit(censor.policy.max_cost_micros, run_limit_micros)
    with _GRAPH_BUDGET_RESERVATION_LOCK:
        state = _GRAPH_BUDGET_RESERVATIONS.get(censor.recorder)
        if state is None:
            state = _GraphBudgetReservationState()
            _GRAPH_BUDGET_RESERVATIONS[censor.recorder] = state
        if state.run_budget_manager is None:
            state.run_budget_manager = BudgetManager(run_limit)
        else:
            state.run_budget_manager.tighten_limit(run_limit)
        parent = state.run_budget_manager
        if pool_id is not None:
            pool_manager = state.pool_budget_managers.get(pool_id)
            if pool_manager is None:
                pool_manager = BudgetManager(pool_limit_micros, parent=parent)
                state.pool_budget_managers[pool_id] = pool_manager
            else:
                pool_manager.tighten_limit(pool_limit_micros)
            parent = pool_manager
    return BudgetManager(invocation_limit_micros, parent=parent)


def _preflight_graph_budget(
    censor: GraphBudgetCensor | None,
    request: ModelRequest,
    model_key: str,
    *,
    budget_model_key: str | None = None,
    billing_mode: BillingMode = "api",
) -> _GraphBudgetReservation:
    """Atomically reserve estimated run budget before a provider attempt can perform I/O."""
    if censor is None:
        return _GraphBudgetReservation(estimated_usage=UsageStats())
    policy = censor.policy
    if any(not isinstance(part, TextPart) for part in request.parts):
        raise ModelBudgetExceededError("GraphRun model input cannot be budgeted")
    input_text = request.to_text_prompt(include_system=True)
    estimated_input_tokens = max(1, len(input_text.encode("utf-8")) + 32)
    effective_model_key = budget_model_key or model_key
    provider = effective_model_key.partition("/")[0]
    subscription = billing_mode == "subscription"
    minimum_cost_micros = (
        0 if subscription else estimate_model_request_cost(effective_model_key, provider, request)
    )
    estimated_usage = UsageStats(
        input_tokens=estimated_input_tokens,
        output_tokens=request.max_output_tokens or 1,
        cost_micros=None if subscription else minimum_cost_micros,
        billing_mode=billing_mode,
    )
    with _GRAPH_BUDGET_RESERVATION_LOCK:
        snapshot = censor.recorder.control_snapshot()
        state = _GRAPH_BUDGET_RESERVATIONS.get(censor.recorder)
        pending_input_tokens = state.input_tokens if state is not None else 0
        pending_cost_micros = state.cost_micros if state is not None else 0
        remaining_input_tokens = (
            policy.max_input_tokens - snapshot.input_tokens - pending_input_tokens
        )
        remaining_cost_micros = policy.max_cost_micros - snapshot.cost_micros - pending_cost_micros
        if estimated_input_tokens > remaining_input_tokens or (
            not subscription and remaining_cost_micros < minimum_cost_micros
        ):
            raise ModelBudgetExceededError("GraphRun model budget exhausted")
        if state is None:
            state = _GraphBudgetReservationState()
            _GRAPH_BUDGET_RESERVATIONS[censor.recorder] = state
        state.input_tokens += estimated_input_tokens
        state.cost_micros += minimum_cost_micros
        return _GraphBudgetReservation(
            estimated_usage=estimated_usage,
            state=state,
            input_tokens=estimated_input_tokens,
            cost_micros=minimum_cost_micros,
        )


def _normalized_usage(usage: UsageStats | None) -> tuple[int, int, int, int]:
    """Validate provider usage once and convert cost to integer microdollars."""
    if usage is None:
        return 0, 0, 0, 0

    input_tokens = usage.input_tokens or 0
    output_tokens = usage.output_tokens or 0
    supplied_total = usage.total_tokens
    if input_tokens < 0 or output_tokens < 0 or (supplied_total is not None and supplied_total < 0):
        raise ModelError("Model usage is invalid", provider_info=None)

    total_tokens = input_tokens + output_tokens
    if supplied_total is not None and supplied_total != total_tokens:
        raise ModelError("Model usage is invalid", provider_info=None)

    for cost in (usage.input_cost, usage.output_cost, usage.total_cost):
        if cost is not None and (cost < 0 or not math.isfinite(cost)):
            raise ModelError("Model usage is invalid", provider_info=None)

    total_cost = usage.total_cost or 0.0
    reported_micros = round(total_cost * 1_000_000)
    if usage.cost_micros is not None and usage.total_cost is not None:
        if usage.cost_micros != reported_micros:
            raise ModelError("Model usage cost is inconsistent", provider_info=None)
    return (
        input_tokens,
        output_tokens,
        total_tokens,
        (usage.cost_micros if usage.cost_micros is not None else reported_micros),
    )


def _usage_cost_micros(usage: UsageStats | None, model_key: str) -> int | None:
    """Resolve provider usage to canonical integer microdollars when possible."""
    if usage is None:
        return None
    if usage.billing_mode == "subscription":
        return 0  # nothing to charge; never price a CLI model key from the catalog
    if usage.cost_micros is not None:
        return usage.cost_micros
    if usage.total_cost is not None:
        return max(0, math.ceil(usage.total_cost * 1_000_000))
    if usage.input_tokens is None and usage.output_tokens is None:
        return None
    from .pricing import calculate_model_cost

    estimate = calculate_model_cost(
        model_key,
        usage.input_tokens or 0,
        usage.output_tokens or 0,
        phase="settlement",
        provider_details=usage.provider_details,
    )
    return max(0, math.ceil(estimate.total_cost * 1_000_000)) if estimate is not None else None


def _failure_code(error: BaseException) -> str:
    """Map a provider failure to a bounded classification without its message."""
    if isinstance(error, (asyncio.CancelledError, GeneratorExit)):
        return "cancelled"
    if isinstance(error, ModelError):
        return error.code
    return "provider_error"


@dataclass(frozen=True, slots=True)
class AttemptPlan:
    """Caller-resolved identity and budget inputs for one provider attempt.

    ``estimate_cost`` runs only when this attempt opens its own reservation.
    ``get_graph_censor`` is read when the attempt opens its budget.
    ``adopt_active_reservation`` makes the attempt settle a reservation the
    caller (a model pool) already holds.
    """

    attempt: InvocationAttempt
    request: ModelRequest
    provider_info: ProviderInfo
    record_scope: InvocationRecordScope
    settlement_model_key: str
    estimate_cost: Callable[[], int]
    get_graph_censor: Callable[[], GraphBudgetCensor | None]
    preflight_model_key: str | None = None
    adopt_active_reservation: bool = True
    billing_mode: BillingMode = "api"


def _failure_record(
    plan: AttemptPlan,
    *,
    error: BaseException | None = None,
    error_code: str | None = None,
) -> SafeModelTelemetryRecord:
    attempt = plan.attempt
    cancelled = isinstance(error, (asyncio.CancelledError, GeneratorExit))
    status: InvocationStatus = "cancelled" if cancelled else "failed"
    return SafeModelTelemetryRecord(
        invocation_id=attempt.invocation_id,
        attempt_id=attempt.attempt_id,
        record_scope=plan.record_scope,
        operation=attempt.operation,
        status=status,
        model_key=attempt.model_key,
        provider=plan.provider_info.provider,
        model_name=plan.provider_info.model_name,
        prompt_ref=attempt.prompt_ref,
        prompt_version=attempt.prompt_version,
        registration_hash=attempt.registration_hash,
        guidance_evidence=attempt.guidance_evidence,
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
        cost_micros=None if plan.billing_mode == "subscription" else 0,
        billing_mode=plan.billing_mode,
        error_code=error_code or (_failure_code(error) if error is not None else "provider_error"),
        fault_class=(
            None
            if cancelled
            else classify_exception(error)
            if error is not None
            else UPSTREAM_FAULT
        ),
    )


def _success_record(plan: AttemptPlan, usage: UsageStats | None) -> SafeModelTelemetryRecord:
    attempt = plan.attempt
    input_tokens, output_tokens, total_tokens, cost_micros = _normalized_usage(usage)
    provider_details = (
        usage.provider_details
        if usage is not None and plan.record_scope == "provider_attempt"
        else None
    )
    if provider_details is not None:
        schema = provider_usage_schema(plan.provider_info.provider)
        if schema is None:
            raise ModelError("Provider usage schema is unavailable", provider_info=None)
        try:
            provider_details.validate_against(
                schema,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except ValueError as exc:
            raise ModelError(
                "Model provider usage details are invalid", provider_info=None
            ) from exc
    return SafeModelTelemetryRecord(
        invocation_id=attempt.invocation_id,
        attempt_id=attempt.attempt_id,
        record_scope=plan.record_scope,
        operation=attempt.operation,
        status="succeeded",
        model_key=attempt.model_key,
        provider=plan.provider_info.provider,
        model_name=plan.provider_info.model_name,
        prompt_ref=attempt.prompt_ref,
        prompt_version=attempt.prompt_version,
        registration_hash=attempt.registration_hash,
        guidance_evidence=attempt.guidance_evidence,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        cost_micros=None if plan.billing_mode == "subscription" else cost_micros,
        billing_mode=plan.billing_mode,
        provider_details=provider_details,
    )


class _AttemptBudget:
    """Hold the graph and hierarchical budget reservations of one attempt."""

    def __init__(self, plan: AttemptPlan) -> None:
        self._plan = plan
        self._graph: _GraphBudgetReservation | None = None
        self._reservation: BudgetReservation | None = None
        self._token: Token[BudgetReservation | None] | None = None

    @property
    def estimated_usage(self) -> UsageStats | None:
        return self._graph.estimated_usage if self._graph is not None else None

    async def open(self) -> None:
        """Preflight, reserve, and mark both ledgers as crossing into provider I/O."""
        plan = self._plan
        self._graph = _preflight_graph_budget(
            plan.get_graph_censor(),
            plan.request,
            plan.attempt.model_key,
            budget_model_key=plan.preflight_model_key,
            billing_mode=plan.billing_mode,
        )
        current = get_active_budget_reservation()
        if current is not None:
            if plan.adopt_active_reservation:
                self._reservation = current
        elif (manager := get_active_budget_manager()) is not None:
            self._reservation = await manager.reserve(plan.estimate_cost())
            self._token = set_active_budget_reservation(self._reservation)
        self._graph.mark_provider_started()
        if self._reservation is not None:
            self._reservation.mark_provider_started()

    async def settle(self, usage: UsageStats | None) -> None:
        """Reconcile actual provider cost or retain the full estimate when unknown."""
        reservation = self._reservation
        if reservation is not None and not reservation.is_settled:
            cost_micros = _usage_cost_micros(usage, self._plan.settlement_model_key)
            await asyncio.shield(reservation.settle(cost_micros))

    async def reconcile(self, *, succeeded: bool, usage: UsageStats | None = None) -> None:
        """Settle what remains and release graph capacity."""
        await self.settle(usage)
        if self._graph is not None:
            self._graph.release(retain_spend=self._graph.provider_started and not succeeded)

    async def close(self, *, succeeded: bool, usage: UsageStats | None = None) -> None:
        """Reconcile both ledgers and reset the owned token."""
        await self.reconcile(succeeded=succeeded, usage=usage)
        if self._token is not None:
            reset_active_budget_reservation(self._token)


async def run_unary_attempt(
    plan: AttemptPlan,
    observer: ModelInvocationObserver,
    invoke: Callable[[], Awaitable[ModelResponse]],
    *,
    estimate_missing_usage: bool = False,
    release_unrecorded_success: bool = False,
    settle_before_failure_notice: bool = False,
) -> ModelInvocationResult:
    """Run one request/response provider attempt with its evidence and budget.

    Provider and accounting errors are reported to the observer and re-raised.
    ``estimate_missing_usage`` records the preflight estimate for a provider that
    reports no usage. ``release_unrecorded_success`` frees graph capacity even
    when the success delivery of an already recorded response fails.
    ``settle_before_failure_notice`` reconciles the ledgers before the observer
    receives a provider or accounting failure.
    """
    await notify_started(observer, plan.attempt, plan.request)
    budget = _AttemptBudget(plan)
    succeeded = False
    try:
        try:
            await budget.open()
            response = await invoke()
            await budget.settle(response.usage)
            if estimate_missing_usage and response.usage is None:
                response = response.model_copy(update={"usage": budget.estimated_usage})
            telemetry = _success_record(plan, response.usage)
        except BaseException as error:
            if settle_before_failure_notice:
                await budget.reconcile(succeeded=False)
            await notify_failed(observer, _failure_record(plan, error=error))
            raise
        succeeded = release_unrecorded_success
        await notify_succeeded(observer, telemetry, response)
        succeeded = True
        return ModelInvocationResult(response=response, telemetry=telemetry)
    finally:
        await budget.close(succeeded=succeeded)


async def run_stream_attempt(
    plan: AttemptPlan,
    observer: ModelInvocationObserver,
    open_stream: Callable[[], ModelStream],
) -> AsyncGenerator[ModelStreamEvent, None]:
    """Relay one provider stream with its evidence and budget.

    An ``ErrorEvent`` is reported once and yielded as the final event. A stream
    that ends without a completed response raises ``ModelError``.
    """
    await notify_started(observer, plan.attempt, plan.request)
    budget = _AttemptBudget(plan)
    response: ModelResponse | None = None
    iterator: ModelStream | None = None
    succeeded = False
    failure_notified = False
    try:
        try:
            await budget.open()
            iterator = open_stream()
            async for event in iterator:
                if isinstance(event, ErrorEvent):
                    failure_notified = True
                    await notify_failed(
                        observer, _failure_record(plan, error_code="provider_error")
                    )
                    yield event
                    return
                yield event
            response = iterator.response
            if response is None:
                raise ModelError(
                    "Model stream ended without a completed response",
                    provider_info=plan.provider_info,
                )
            telemetry = _success_record(plan, response.usage)
        except BaseException as error:
            if not failure_notified:
                failure_notified = True
                await notify_failed(observer, _failure_record(plan, error=error))
            raise
        finally:
            if iterator is not None:
                await close_model_stream(iterator)
        await notify_succeeded(observer, telemetry, response)
        succeeded = True
    finally:
        await budget.close(
            succeeded=succeeded,
            usage=response.usage if succeeded and response is not None else None,
        )


__all__ = [
    "SAFE_TELEMETRY_LABEL",
    "AttemptPlan",
    "GraphBudgetCensor",
    "InvocationAttempt",
    "InvocationOperation",
    "InvocationRecordScope",
    "InvocationStatus",
    "ModelInvocationObserver",
    "ModelInvocationResult",
    "RequiredModelInvocationObserver",
    "SafeModelTelemetryRecord",
    "graph_run_budget_manager_for_censor",
    "is_fail_closed_observer",
    "notify_failed",
    "notify_started",
    "notify_succeeded",
    "run_stream_attempt",
    "run_unary_attempt",
]
