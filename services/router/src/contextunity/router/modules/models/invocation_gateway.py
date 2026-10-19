"""Router-owned boundary for normalized model invocation accounting.

Only gateway adapters may call a provider-facing ``BaseLLM`` method.  The
gateway deliberately returns provider content to its caller, while exposing a
separate closed telemetry record that cannot contain prompt, response, tool,
credential, or exception content.
"""

from __future__ import annotations

import asyncio
import math
import threading
import time
import weakref
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from contextvars import Token
from dataclasses import dataclass, field
from typing import ClassVar, Literal, Protocol, runtime_checkable
from uuid import UUID, uuid4

from contextunity.core import get_contextunit_logger
from contextunity.core.faults import UPSTREAM_FAULT, FaultClass, classify_exception
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.agentic_guidance import (
    AgenticGuidanceEvidence,
    InvocationOrigin,
)
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from contextunity.core.types import WireValue
from pydantic import BaseModel, ConfigDict, Field

from ..observability.run_evidence import EvidenceHash
from ..observability.run_recorder_port import RunRecorder
from .agentic_guidance import AgenticGuidancePolicy
from .base import (
    BaseClassifier,
    BaseLLM,
    close_model_stream,
    estimate_model_request_cost,
    validate_classifier_result,
)
from .base import (
    BaseModel as RouterModel,
)
from .budget import (
    BudgetManager,
    BudgetReservation,
    get_active_budget_manager,
    get_active_budget_reservation,
    minimum_budget_limit,
    reset_active_budget_reservation,
    set_active_budget_reservation,
)
from .fallback_context import (
    FallbackProviderAttemptExecutor,
    reset_fallback_provider_attempt_executor,
    set_fallback_provider_attempt_executor,
)
from .provider_usage import provider_usage_schema
from .types import (
    ErrorEvent,
    FinalTextEvent,
    ModelBudgetExceededError,
    ModelCapability,
    ModelCapabilityError,
    ModelError,
    ModelExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ModelType,
    ProviderInfo,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
)

type InvocationOperation = Literal["generate", "stream", "tool_bound", "classify"]
type InvocationStatus = Literal["succeeded", "failed", "cancelled"]
type InvocationRecordScope = Literal["logical_invocation", "provider_attempt"]

logger = get_contextunit_logger(__name__)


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


def graph_run_budget_manager_for_classification(
    *,
    run_limit_micros: int | None,
    pool_id: str | None,
    pool_limit_micros: int | None,
    invocation_limit_micros: int | None,
) -> BudgetManager | None:
    """Create a per-call ledger backed by shared GraphRun and model-pool ledgers."""
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_router_censor,
    )

    censor = get_active_router_censor()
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
    request: ModelRequest,
    model_key: str,
    *,
    budget_model_key: str | None = None,
) -> _GraphBudgetReservation:
    """Atomically reserve estimated run budget before a provider attempt can perform I/O."""
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_router_censor,
    )

    censor = get_active_router_censor()
    if censor is None:
        return _GraphBudgetReservation(estimated_usage=UsageStats())
    policy = censor.policy
    if any(not isinstance(part, TextPart) for part in request.parts):
        raise ModelBudgetExceededError("GraphRun model input cannot be budgeted")
    input_text = request.to_text_prompt(include_system=True)
    estimated_input_tokens = max(1, len(input_text.encode("utf-8")) + 32)
    effective_model_key = budget_model_key or model_key
    provider = effective_model_key.partition("/")[0]
    minimum_cost_micros = estimate_model_request_cost(
        effective_model_key,
        provider,
        request,
    )
    estimated_usage = UsageStats(
        input_tokens=estimated_input_tokens,
        output_tokens=request.max_output_tokens or 1,
        cost_micros=minimum_cost_micros,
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
        if (
            estimated_input_tokens > remaining_input_tokens
            or remaining_cost_micros < minimum_cost_micros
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


_SAFE_TELEMETRY_LABEL = r"^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,255}$"
_SAFE_ERROR_CODE = r"^[A-Za-z][A-Za-z0-9_]{0,63}$"
_POLICY_OVERRIDE_KEYS = {
    "origin",
    "invocation_origin",
    "purpose",
    "invocation_purpose",
    "mode",
    "outcome",
    "guidance",
    "agentic_guidance",
    "guidance_mode",
    "descriptor",
    "artifact_id",
    "artifact_version",
    "artifact_digest",
    "content_digest",
    "policy_version",
    "policy_digest",
    "release_id",
}


class ModelInvocationContext(BaseModel):
    """Registered caller provenance safe to persist or export.

    Production callers use the named constructors below. The gateway derives
    purpose and applicability from ``origin``; no caller can submit purpose,
    guidance mode, artifact identity, content, or policy version.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    origin: InvocationOrigin
    prompt_ref: str | None = Field(default=None, pattern=_SAFE_TELEMETRY_LABEL)
    prompt_version: str | None = Field(default=None, pattern=_SAFE_TELEMETRY_LABEL)

    @classmethod
    def graph_llm_node(
        cls,
        *,
        prompt_ref: str | None = None,
        prompt_version: str | None = None,
    ) -> "ModelInvocationContext":
        return cls(
            origin=InvocationOrigin.GRAPH_LLM_NODE,
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
        )

    @classmethod
    def compiled_agent(
        cls,
        *,
        prompt_ref: str | None = None,
        prompt_version: str | None = None,
    ) -> "ModelInvocationContext":
        return cls(
            origin=InvocationOrigin.COMPILED_AGENT,
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
        )

    @classmethod
    def dispatcher_agent(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.DISPATCHER_AGENT)

    @classmethod
    def platform_generation(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_GENERATION)

    @classmethod
    def platform_classify(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_CLASSIFY)

    @classmethod
    def platform_generate_content(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_GENERATE_CONTENT)

    @classmethod
    def platform_review_content(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_REVIEW_CONTENT)

    @classmethod
    def platform_filter_content(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_FILTER_CONTENT)

    @classmethod
    def platform_plan_content(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_PLAN_CONTENT)

    @classmethod
    def platform_match_semantic(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_MATCH_SEMANTIC)

    @classmethod
    def platform_sql(
        cls,
        *,
        prompt_ref: str | None = None,
        prompt_version: str | None = None,
    ) -> "ModelInvocationContext":
        return cls(
            origin=InvocationOrigin.PLATFORM_SQL,
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
        )

    @classmethod
    def platform_intent(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_INTENT)

    @classmethod
    def platform_no_results(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_NO_RESULTS)

    @classmethod
    def platform_rlm(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_RLM)

    @classmethod
    def platform_suggest(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_SUGGEST)

    @classmethod
    def platform_synthesizer(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.PLATFORM_SYNTHESIZER)

    @classmethod
    def ner_extraction(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.NER_EXTRACTION)

    @classmethod
    def keyphrase_extraction(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.KEYPHRASE_EXTRACTION)

    @classmethod
    def auto_extract(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.AUTO_EXTRACT)

    @classmethod
    def cli_model_probe(cls) -> "ModelInvocationContext":
        return cls(origin=InvocationOrigin.CLI_MODEL_PROBE)


class InvocationAttempt(BaseModel):
    """One logical invocation and provider-attempt identity pair."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    invocation_id: UUID
    attempt_id: UUID
    parent_attempt_id: UUID | None = None
    operation: InvocationOperation
    model_key: str = Field(pattern=_SAFE_TELEMETRY_LABEL)
    prompt_ref: str | None = Field(default=None, pattern=_SAFE_TELEMETRY_LABEL)
    prompt_version: str | None = Field(default=None, pattern=_SAFE_TELEMETRY_LABEL)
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
    model_key: str = Field(pattern=_SAFE_TELEMETRY_LABEL)
    provider: str = Field(pattern=_SAFE_TELEMETRY_LABEL)
    model_name: str = Field(pattern=_SAFE_TELEMETRY_LABEL)
    prompt_ref: str | None = Field(default=None, pattern=_SAFE_TELEMETRY_LABEL)
    prompt_version: str | None = Field(default=None, pattern=_SAFE_TELEMETRY_LABEL)
    registration_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    cost_micros: int = Field(ge=0)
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


def _is_fail_closed_observer(observer: ModelInvocationObserver) -> bool:
    return isinstance(observer, RequiredModelInvocationObserver) and observer.fail_closed


@runtime_checkable
class FallbackProviderAttemptObserver(Protocol):
    """Supplies the observer permitted to see fallback child attempts."""

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Return an observer for one provider attempt beneath a logical fallback."""
        ...


@runtime_checkable
class ToolBoundModelAdapter(Protocol):
    """Typed provider adapter for a LangChain-bound tool invocation."""

    @property
    def model_key(self) -> str:
        """Return the Router-resolved provider-qualified model key."""
        ...

    @property
    def provider_info(self) -> ProviderInfo:
        """Return the provider identity for a normalized result."""
        ...

    def input_texts(self) -> tuple[str, ...]:
        """Expose caller-owned text only for exact duplicate-artifact rejection."""
        ...

    def input_policy_keys(self) -> tuple[str, ...]:
        """Expose message metadata keys so caller policy overrides can be rejected."""
        ...

    def capture_request(self, *, guidance: str | None) -> ModelRequest:
        """Return the exact bounded provider-bound visible message projection."""
        ...

    async def invoke_model_response(self, *, guidance: str | None) -> ModelResponse:
        """Apply gateway-resolved guidance, then return one normalized response."""
        ...


class _NoopModelInvocationObserver:
    """Default observer for callers without a compatibility callback."""

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        _ = attempt, request

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        _ = record, response

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        _ = record


class CompositeModelInvocationObserver(ModelInvocationObserver):
    """Deliver required evidence strictly and isolate optional observer failures."""

    def __init__(self, observers: tuple[ModelInvocationObserver, ...]) -> None:
        if not observers:
            raise ValueError("Model invocation observer set cannot be empty")
        self._observers = observers

    @property
    def fail_closed(self) -> bool:
        return any(_is_fail_closed_observer(observer) for observer in self._observers)

    @staticmethod
    async def _started(
        observer: ModelInvocationObserver,
        attempt: InvocationAttempt,
        request: ModelRequest,
    ) -> None:
        try:
            await observer.on_started(attempt, request)
        except Exception:
            if _is_fail_closed_observer(observer):
                raise
            logger.warning("Optional model observer start failed")

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        for observer in self._observers:
            await self._started(observer, attempt, request)

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        for observer in self._observers:
            try:
                await observer.on_succeeded(record, response)
            except Exception:
                if _is_fail_closed_observer(observer):
                    raise
                logger.warning("Optional model observer completion failed")

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        for observer in self._observers:
            try:
                await observer.on_failed(record)
            except Exception:
                if _is_fail_closed_observer(observer):
                    raise
                logger.warning("Optional model observer failure reporting failed")

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Keep child attempts only in observers that explicitly accept them."""
        child_observers = tuple(
            observer.fallback_provider_attempt_observer()
            for observer in self._observers
            if isinstance(observer, FallbackProviderAttemptObserver)
        )
        if not child_observers:
            return _NoopModelInvocationObserver()
        if len(child_observers) == 1:
            return child_observers[0]
        return CompositeModelInvocationObserver(child_observers)


class RunRecorderModelInvocationObserver(ModelInvocationObserver):
    """Make the sole request recorder authoritative for model-attempt evidence."""

    def __init__(self, recorder: RunRecorder) -> None:
        self._recorder = recorder

    @property
    def fail_closed(self) -> bool:
        return True

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        _ = request
        self._recorder.record_model_start(
            attempt.attempt_id,
            operation_name=attempt.model_key,
            parent_attempt_id=attempt.parent_attempt_id,
            guidance_evidence=attempt.guidance_evidence,
        )

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        _ = response
        self._recorder.record_model_end(
            record.attempt_id,
            status="succeeded",
            input_tokens=(
                0 if record.record_scope == "logical_invocation" else record.input_tokens
            ),
            output_tokens=(
                0 if record.record_scope == "logical_invocation" else record.output_tokens
            ),
            cost_micros=(0 if record.record_scope == "logical_invocation" else record.cost_micros),
            provider_details=(
                None if record.record_scope == "logical_invocation" else record.provider_details
            ),
        )

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        self._recorder.record_model_end(
            record.attempt_id,
            status="cancelled" if record.status == "cancelled" else "failed",
            error_code=record.error_code,
        )

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Keep provider attempts in the same sole request-scoped recorder."""
        return self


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


async def _reserve_budget_attempt(
    model: RouterModel,
    request: ModelRequest,
) -> tuple[BudgetReservation | None, Token[BudgetReservation | None] | None]:
    """Reserve estimated spend unless a pool already reserved this attempt."""
    current = get_active_budget_reservation()
    if current is not None:
        return current, None
    if get_active_budget_manager() is None:
        return None, None
    return await _reserve_budget_cost(model.estimate_cost(request))


async def _reserve_budget_cost(
    estimated_cost_micros: int,
) -> tuple[BudgetReservation | None, Token[BudgetReservation | None] | None]:
    """Reserve an already-preflighted cost unless a pool holds this attempt."""
    current = get_active_budget_reservation()
    if current is not None:
        return current, None
    manager = get_active_budget_manager()
    if manager is None:
        return None, None
    reservation = await manager.reserve(estimated_cost_micros)
    token = set_active_budget_reservation(reservation)
    return reservation, token


async def _settle_budget_attempt(
    reservation: BudgetReservation | None,
    usage: UsageStats | None,
    model_key: str,
) -> None:
    """Reconcile actual provider cost or retain the full estimate when unknown."""
    if reservation is not None and not reservation.is_settled:
        cost_micros = _usage_cost_micros(usage, model_key)
        await asyncio.shield(reservation.settle(cost_micros))


def _failure_code(error: BaseException) -> str:
    """Map a provider failure to a bounded classification without its message."""
    if isinstance(error, (asyncio.CancelledError, GeneratorExit)):
        return "cancelled"
    if isinstance(error, ModelError):
        return error.code
    return "provider_error"


def _model_key(model: RouterModel) -> str:
    """Use the provider identity when present; preserve a bounded rejection key otherwise."""
    value = model.model_key
    return value or "router/unknown"


def _provider_info(model: RouterModel) -> ProviderInfo:
    """Return the provider identity without accepting caller-supplied metadata."""
    return model.provider_info


class _GatewayFallbackProviderAttemptExecutor(FallbackProviderAttemptExecutor):
    """Bind one fallback model's provider attempts to its logical invocation."""

    def __init__(
        self,
        gateway: "ModelInvocationGateway",
        logical_attempt: InvocationAttempt,
        retry_policy: RetryPolicy | None,
    ) -> None:
        self._gateway = gateway
        self._logical_attempt = logical_attempt
        self._retry_policy = retry_policy

    async def generate(self, model: BaseLLM, request: ModelRequest) -> ModelResponse:
        """Run one selected candidate as a child provider attempt."""
        result = await self._gateway.generate_with_retry(
            model,
            request,
            invocation_id=self._logical_attempt.invocation_id,
            operation=self._logical_attempt.operation,
            prompt_ref=self._logical_attempt.prompt_ref,
            prompt_version=self._logical_attempt.prompt_version,
            parent_attempt_id=self._logical_attempt.attempt_id,
            record_scope="provider_attempt",
            observer=self._gateway.fallback_provider_attempt_observer(),
            retry_policy=self._retry_policy,
            guidance_evidence=None,
        )
        return result.response

    async def stream(
        self,
        model: BaseLLM,
        request: ModelRequest,
    ) -> AsyncGenerator[ModelStreamEvent, None]:
        """Run one selected streaming candidate as a child provider attempt."""
        delegate = self._gateway.stream_attempt(
            model,
            request,
            invocation_id=self._logical_attempt.invocation_id,
            operation=self._logical_attempt.operation,
            prompt_ref=self._logical_attempt.prompt_ref,
            prompt_version=self._logical_attempt.prompt_version,
            parent_attempt_id=self._logical_attempt.attempt_id,
            record_scope="provider_attempt",
            observer=self._gateway.fallback_provider_attempt_observer(),
            guidance_evidence=None,
        )
        try:
            async for event in delegate:
                yield event
        finally:
            await delegate.aclose()


class ModelInvocationGateway:
    """Single Router entry for normalized logical and provider attempts."""

    def __init__(
        self,
        guidance_policy: AgenticGuidancePolicy,
        observer: ModelInvocationObserver | None = None,
        *,
        registration_hash: EvidenceHash | None = None,
    ) -> None:
        self._guidance_policy = guidance_policy
        self._observer: ModelInvocationObserver = observer or _NoopModelInvocationObserver()
        self._registration_hash = registration_hash.value if registration_hash is not None else None

    @staticmethod
    def _reject_policy_overrides(keys: tuple[str, ...]) -> None:
        overrides = sorted(set(keys) & _POLICY_OVERRIDE_KEYS)
        if overrides:
            raise ValueError("model request contains caller-owned guidance policy fields")

    def _apply_guidance(
        self,
        request: ModelRequest,
        context: ModelInvocationContext,
    ) -> tuple[ModelRequest, AgenticGuidanceEvidence]:
        self._reject_policy_overrides(tuple(request.metadata) + tuple(request.provider_config))
        evidence = self._guidance_policy.resolve(context.origin)
        input_texts = tuple(part.text for part in request.parts if isinstance(part, TextPart))
        system = self._guidance_policy.apply(
            system=request.system,
            input_texts=input_texts,
            evidence=evidence,
        )
        return request.model_copy(update={"system": system}, deep=True), evidence

    @staticmethod
    def _is_fallback_model(model: BaseLLM) -> bool:
        """Identify the registry wrapper without coupling provider implementations to it."""
        from .registry.fallback import FallbackModel

        return isinstance(model, FallbackModel)

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Select only observers allowed to receive provider-attempt children."""
        if isinstance(self._observer, FallbackProviderAttemptObserver):
            return self._observer.fallback_provider_attempt_observer()
        return _NoopModelInvocationObserver()

    @staticmethod
    async def _notify_started(
        observer: ModelInvocationObserver,
        attempt: InvocationAttempt,
        request: ModelRequest,
    ) -> None:
        try:
            await observer.on_started(attempt, request)
        except Exception:
            if _is_fail_closed_observer(observer):
                raise
            logger.warning("Optional model callback start failed")

    @staticmethod
    async def _notify_succeeded(
        observer: ModelInvocationObserver,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        try:
            await observer.on_succeeded(record, response)
        except Exception:
            if _is_fail_closed_observer(observer):
                raise
            logger.warning("Optional model callback completion failed")

    @staticmethod
    async def _notify_failed(
        observer: ModelInvocationObserver,
        record: SafeModelTelemetryRecord,
    ) -> None:
        try:
            await observer.on_failed(record)
        except Exception:
            if _is_fail_closed_observer(observer):
                raise
            logger.warning("Optional model callback failure reporting failed")

    def _attempt(
        self,
        model: RouterModel,
        *,
        invocation_id: UUID,
        operation: InvocationOperation,
        prompt_ref: str | None,
        prompt_version: str | None,
        parent_attempt_id: UUID | None,
        guidance_evidence: AgenticGuidanceEvidence | None,
    ) -> InvocationAttempt:
        return InvocationAttempt(
            invocation_id=invocation_id,
            attempt_id=uuid4(),
            parent_attempt_id=parent_attempt_id,
            operation=operation,
            model_key=_model_key(model),
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
            registration_hash=self._registration_hash,
            guidance_evidence=guidance_evidence,
        )

    @staticmethod
    def _failure_record(
        attempt: InvocationAttempt,
        *,
        provider_info: ProviderInfo,
        record_scope: InvocationRecordScope,
        error: BaseException | None = None,
        error_code: str | None = None,
        fault_class: FaultClass | None = None,
    ) -> SafeModelTelemetryRecord:
        cancelled = isinstance(error, (asyncio.CancelledError, GeneratorExit))
        status: InvocationStatus = "cancelled" if cancelled else "failed"
        return SafeModelTelemetryRecord(
            invocation_id=attempt.invocation_id,
            attempt_id=attempt.attempt_id,
            record_scope=record_scope,
            operation=attempt.operation,
            status=status,
            model_key=attempt.model_key,
            provider=provider_info.provider,
            model_name=provider_info.model_name,
            prompt_ref=attempt.prompt_ref,
            prompt_version=attempt.prompt_version,
            registration_hash=attempt.registration_hash,
            guidance_evidence=attempt.guidance_evidence,
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            cost_micros=0,
            error_code=error_code
            or (_failure_code(error) if error is not None else "provider_error"),
            fault_class=(
                None
                if cancelled
                else fault_class
                if fault_class is not None
                else classify_exception(error)
                if error is not None
                else UPSTREAM_FAULT
            ),
        )

    @staticmethod
    def _success_record(
        attempt: InvocationAttempt,
        *,
        provider_info: ProviderInfo,
        record_scope: InvocationRecordScope,
        usage: UsageStats | None,
    ) -> SafeModelTelemetryRecord:
        input_tokens, output_tokens, total_tokens, cost_micros = _normalized_usage(usage)
        provider_details = (
            usage.provider_details
            if usage is not None and record_scope == "provider_attempt"
            else None
        )
        if provider_details is not None:
            schema = provider_usage_schema(provider_info.provider)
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
            record_scope=record_scope,
            operation=attempt.operation,
            status="succeeded",
            model_key=attempt.model_key,
            provider=provider_info.provider,
            model_name=provider_info.model_name,
            prompt_ref=attempt.prompt_ref,
            prompt_version=attempt.prompt_version,
            registration_hash=attempt.registration_hash,
            guidance_evidence=attempt.guidance_evidence,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_micros=cost_micros,
            provider_details=(None if record_scope == "logical_invocation" else provider_details),
        )

    async def _generate_attempt(
        self,
        model: BaseLLM,
        request: ModelRequest,
        *,
        invocation_id: UUID,
        operation: InvocationOperation,
        prompt_ref: str | None,
        prompt_version: str | None,
        parent_attempt_id: UUID | None,
        record_scope: InvocationRecordScope,
        observer: ModelInvocationObserver,
        retry_policy: RetryPolicy | None,
        guidance_evidence: AgenticGuidanceEvidence | None,
        attempt: InvocationAttempt | None = None,
    ) -> ModelInvocationResult:
        resolved_attempt = attempt or self._attempt(
            model,
            invocation_id=invocation_id,
            operation=operation,
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
            parent_attempt_id=parent_attempt_id,
            guidance_evidence=guidance_evidence,
        )
        await self._notify_started(observer, resolved_attempt, request)
        reservation: _GraphBudgetReservation | None = None
        budget_reservation: BudgetReservation | None = None
        budget_token: Token[BudgetReservation | None] | None = None
        provider_succeeded = False
        try:
            reservation = _preflight_graph_budget(request, resolved_attempt.model_key)
            budget_reservation, budget_token = await _reserve_budget_attempt(model, request)
            reservation.mark_provider_started()
            if budget_reservation is not None:
                budget_reservation.mark_provider_started()
            response = await model.generate(request, retry_policy=retry_policy)
            await _settle_budget_attempt(
                budget_reservation,
                response.usage,
                model.budget_model_key,
            )
            telemetry = self._success_record(
                resolved_attempt,
                provider_info=_provider_info(model),
                record_scope=record_scope,
                usage=response.usage,
            )
        except BaseException as error:
            try:
                failure = self._failure_record(
                    resolved_attempt,
                    provider_info=_provider_info(model),
                    record_scope=record_scope,
                    error=error,
                )
                await self._notify_failed(observer, failure)
            finally:
                if budget_reservation is not None and not budget_reservation.is_settled:
                    await _settle_budget_attempt(
                        budget_reservation,
                        None,
                        model.budget_model_key,
                    )
                if reservation is not None:
                    reservation.release(retain_spend=reservation.provider_started)
                if budget_token is not None:
                    reset_active_budget_reservation(budget_token)
            raise
        try:
            await self._notify_succeeded(observer, telemetry, response)
            provider_succeeded = True
            return ModelInvocationResult(response=response, telemetry=telemetry)
        finally:
            reservation.release(
                retain_spend=reservation.provider_started and not provider_succeeded,
            )
            if budget_token is not None:
                reset_active_budget_reservation(budget_token)

    async def generate_with_retry(
        self,
        model: BaseLLM,
        request: ModelRequest,
        *,
        invocation_id: UUID,
        operation: InvocationOperation,
        prompt_ref: str | None,
        prompt_version: str | None,
        parent_attempt_id: UUID | None,
        record_scope: InvocationRecordScope,
        observer: ModelInvocationObserver,
        retry_policy: RetryPolicy | None,
        guidance_evidence: AgenticGuidanceEvidence | None,
    ) -> ModelInvocationResult:
        """Record each retry as a distinct provider attempt before provider I/O."""
        policy = retry_policy or RetryPolicy()
        single_attempt_policy = policy.model_copy(update={"max_attempts": 1})
        started_at = time.monotonic()

        for retry_index in range(policy.max_attempts):
            try:
                return await self._generate_attempt(
                    model,
                    request,
                    invocation_id=invocation_id,
                    operation=operation,
                    prompt_ref=prompt_ref,
                    prompt_version=prompt_version,
                    parent_attempt_id=parent_attempt_id,
                    record_scope=record_scope,
                    observer=observer,
                    retry_policy=single_attempt_policy,
                    guidance_evidence=guidance_evidence,
                )
            except Exception as error:
                retryable = model.is_retryable(error, policy)
                exhausted = retry_index >= policy.max_attempts - 1
                timed_out = time.monotonic() - started_at >= policy.timeout_sec
                if not retryable or exhausted or timed_out:
                    raise
                delay = model.compute_retry_delay(policy, retry_index)
                if delay > 0:
                    await asyncio.sleep(delay)

        raise ModelError("Model retry loop ended unexpectedly", provider_info=None)

    async def generate(
        self,
        model: BaseLLM,
        request: ModelRequest,
        *,
        context: ModelInvocationContext,
        retry_policy: RetryPolicy | None = None,
    ) -> ModelInvocationResult:
        """Apply the registered caller policy once before any provider attempt."""
        guided_request, guidance_evidence = self._apply_guidance(request, context)
        invocation_id = uuid4()
        if not self._is_fallback_model(model):
            return await self.generate_with_retry(
                model,
                guided_request,
                invocation_id=invocation_id,
                operation="generate",
                prompt_ref=context.prompt_ref,
                prompt_version=context.prompt_version,
                parent_attempt_id=None,
                record_scope="provider_attempt",
                observer=self._observer,
                retry_policy=retry_policy,
                guidance_evidence=guidance_evidence,
            )

        logical_attempt = self._attempt(
            model,
            invocation_id=invocation_id,
            operation="generate",
            prompt_ref=context.prompt_ref,
            prompt_version=context.prompt_version,
            parent_attempt_id=None,
            guidance_evidence=guidance_evidence,
        )
        executor = _GatewayFallbackProviderAttemptExecutor(self, logical_attempt, retry_policy)
        context_token = set_fallback_provider_attempt_executor(executor)
        try:
            return await self._generate_attempt(
                model,
                guided_request,
                invocation_id=invocation_id,
                operation="generate",
                prompt_ref=context.prompt_ref,
                prompt_version=context.prompt_version,
                parent_attempt_id=None,
                record_scope="logical_invocation",
                observer=self._observer,
                retry_policy=retry_policy,
                guidance_evidence=guidance_evidence,
                attempt=logical_attempt,
            )
        finally:
            reset_fallback_provider_attempt_executor(context_token)

    async def _classify_attempt(
        self,
        classifier: BaseClassifier,
        request: ClassificationRequest,
        budget_request: ModelRequest,
        *,
        invocation_id: UUID,
        observer: ModelInvocationObserver,
        retry_policy: RetryPolicy,
    ) -> ClassificationResult:
        """Preflight and record one native classifier provider attempt."""
        attempt = self._attempt(
            classifier,
            invocation_id=invocation_id,
            operation="classify",
            prompt_ref=None,
            prompt_version=None,
            parent_attempt_id=None,
            guidance_evidence=None,
        )
        single_attempt_policy = retry_policy.model_copy(update={"max_attempts": 1})
        await self._notify_started(observer, attempt, budget_request)
        reservation: _GraphBudgetReservation | None = None
        budget_reservation: BudgetReservation | None = None
        budget_token: Token[BudgetReservation | None] | None = None
        provider_succeeded = False
        try:
            reservation = _preflight_graph_budget(
                budget_request,
                attempt.model_key,
                budget_model_key=classifier.budget_model_key,
            )
            budget_reservation, budget_token = await _reserve_budget_attempt(
                classifier,
                budget_request,
            )
            reservation.mark_provider_started()
            if budget_reservation is not None:
                budget_reservation.mark_provider_started()
            classifier_response = await classifier.classify_with_usage(
                request,
                retry_policy=single_attempt_policy,
            )
            await _settle_budget_attempt(
                budget_reservation,
                classifier_response.usage,
                classifier.budget_model_key,
            )
            usage = classifier_response.usage or reservation.estimated_usage
            provider_info = _provider_info(classifier)
            telemetry = self._success_record(
                attempt,
                provider_info=provider_info,
                record_scope="provider_attempt",
                usage=usage,
            )
            response = ModelResponse(
                text="",
                usage=usage,
                raw_provider=provider_info,
            )
        except BaseException as error:
            try:
                failure = self._failure_record(
                    attempt,
                    provider_info=_provider_info(classifier),
                    record_scope="provider_attempt",
                    error=error,
                )
                await self._notify_failed(observer, failure)
            finally:
                if budget_reservation is not None and not budget_reservation.is_settled:
                    await _settle_budget_attempt(
                        budget_reservation,
                        None,
                        classifier.budget_model_key,
                    )
                if reservation is not None:
                    reservation.release(retain_spend=reservation.provider_started)
                if budget_token is not None:
                    reset_active_budget_reservation(budget_token)
            raise
        try:
            await self._notify_succeeded(observer, telemetry, response)
            provider_succeeded = True
            return validate_classifier_result(request, classifier_response.result)
        finally:
            reservation.release(
                retain_spend=reservation.provider_started and not provider_succeeded,
            )
            if budget_token is not None:
                reset_active_budget_reservation(budget_token)

    async def _classify_with_retry(
        self,
        classifier: BaseClassifier,
        request: ClassificationRequest,
        budget_request: ModelRequest,
        *,
        invocation_id: UUID,
        observer: ModelInvocationObserver,
        retry_policy: RetryPolicy | None,
    ) -> ClassificationResult:
        """Record each native classifier retry as a separate provider attempt."""
        policy = retry_policy or RetryPolicy()
        started_at = time.monotonic()
        for retry_index in range(policy.max_attempts):
            try:
                return await self._classify_attempt(
                    classifier,
                    request,
                    budget_request,
                    invocation_id=invocation_id,
                    observer=observer,
                    retry_policy=policy,
                )
            except Exception as error:
                retryable = classifier.is_retryable(error, policy)
                exhausted = retry_index >= policy.max_attempts - 1
                timed_out = time.monotonic() - started_at >= policy.timeout_sec
                if not retryable or exhausted or timed_out:
                    raise
                delay = classifier.compute_retry_delay(policy, retry_index)
                if delay > 0:
                    await asyncio.sleep(delay)

        raise ModelError("Classifier retry loop ended unexpectedly", provider_info=None)

    async def classify(
        self,
        request: ClassificationRequest,
        candidates: Sequence[RouterModel],
        *,
        context: ModelInvocationContext | None = None,
        retry_policy: RetryPolicy | None = None,
        provider_config: Mapping[str, WireValue] | None = None,
    ) -> ClassificationResult:
        """Dispatch a typed classification request by declared model capability.

        Native classifiers run before structured-output LLM fallbacks regardless
        of candidate ordering. Native dispatch can run without caller context.
        Structured-output fallback uses the caller-owned context and ``generate()``
        so Router policy, budget, retry, and telemetry apply.
        """
        if not request.options:
            return ClassificationResult(
                status="no_match",
                selected_option_id=None,
                reason_code="no_match",
            )

        from .classifier.fallback import StructuredOutputLLMClassifier

        native_candidates = tuple(
            candidate
            for candidate in candidates
            if isinstance(candidate, BaseClassifier)
            and candidate.model_type is ModelType.CLASSIFIER
            and ModelCapability.CLASSIFICATION in candidate.model_capabilities
            and ModelCapability.STRUCTURED_OUTPUT not in candidate.model_capabilities
        )
        fallback_candidates: tuple[BaseLLM | StructuredOutputLLMClassifier, ...] = tuple(
            candidate
            for candidate in candidates
            if (
                isinstance(candidate, BaseLLM)
                and ModelCapability.STRUCTURED_OUTPUT in candidate.model_capabilities
            )
            or (
                isinstance(candidate, StructuredOutputLLMClassifier)
                and ModelCapability.STRUCTURED_OUTPUT in candidate.model_capabilities
                and ModelCapability.STRUCTURED_OUTPUT in candidate.model.model_capabilities
            )
        )
        if not native_candidates and not fallback_candidates:
            raise ModelCapabilityError("No candidate model supports classification")

        failures: list[ModelError] = []
        budget_request = ModelRequest(parts=[TextPart(text=request.model_dump_json())])
        for classifier in native_candidates:
            try:
                result = await self._classify_with_retry(
                    classifier,
                    request,
                    budget_request,
                    invocation_id=uuid4(),
                    observer=self._observer,
                    retry_policy=retry_policy,
                )
            except ModelBudgetExceededError:
                raise
            except ModelError as error:
                failures.append(error)
                continue
            return validate_classifier_result(request, result)

        for candidate in fallback_candidates:
            if context is None:
                raise ModelCapabilityError(
                    "Structured-output fallback requires caller-provided invocation context"
                )
            model = (
                candidate.model
                if isinstance(candidate, StructuredOutputLLMClassifier)
                else candidate
            )
            try:
                invocation = await self.generate(
                    model,
                    StructuredOutputLLMClassifier.build_model_request(
                        request,
                        provider_config=provider_config,
                    ),
                    context=context,
                    retry_policy=retry_policy,
                )
                result = StructuredOutputLLMClassifier.parse_model_response(invocation.response)
            except ModelBudgetExceededError:
                raise
            except ModelError as error:
                failures.append(error)
                continue
            return validate_classifier_result(request, result)

        if failures:
            raise ModelExhaustedError("All classification candidates failed") from failures[-1]
        raise ModelCapabilityError("No candidate model supports classification")

    async def stream_attempt(
        self,
        model: BaseLLM,
        request: ModelRequest,
        *,
        invocation_id: UUID,
        operation: InvocationOperation,
        prompt_ref: str | None,
        prompt_version: str | None,
        parent_attempt_id: UUID | None,
        record_scope: InvocationRecordScope,
        observer: ModelInvocationObserver,
        guidance_evidence: AgenticGuidanceEvidence | None,
        attempt: InvocationAttempt | None = None,
    ) -> AsyncGenerator[ModelStreamEvent, None]:
        resolved_attempt = attempt or self._attempt(
            model,
            invocation_id=invocation_id,
            operation=operation,
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
            parent_attempt_id=parent_attempt_id,
            guidance_evidence=guidance_evidence,
        )
        await self._notify_started(observer, resolved_attempt, request)
        usage: UsageStats | None = None
        response_text = ""
        provider_iterator: AsyncIterator[ModelStreamEvent] | None = None
        reservation: _GraphBudgetReservation | None = None
        budget_reservation: BudgetReservation | None = None
        budget_token: Token[BudgetReservation | None] | None = None
        provider_succeeded = False
        failure_notified = False
        try:
            try:
                reservation = _preflight_graph_budget(request, resolved_attempt.model_key)
                budget_reservation, budget_token = await _reserve_budget_attempt(model, request)
                reservation.mark_provider_started()
                if budget_reservation is not None:
                    budget_reservation.mark_provider_started()
                provider_iterator = model.stream(request)
                async for event in provider_iterator:
                    if isinstance(event, TextDeltaEvent):
                        response_text += event.delta
                    elif isinstance(event, FinalTextEvent):
                        response_text = event.text
                    elif isinstance(event, UsageEvent):
                        usage = event.usage
                    elif isinstance(event, ErrorEvent):
                        failure = self._failure_record(
                            resolved_attempt,
                            provider_info=_provider_info(model),
                            record_scope=record_scope,
                            error_code="provider_error",
                        )
                        failure_notified = True
                        await self._notify_failed(observer, failure)
                        yield event
                        return
                    yield event
                telemetry = self._success_record(
                    resolved_attempt,
                    provider_info=_provider_info(model),
                    record_scope=record_scope,
                    usage=usage,
                )
            except BaseException as error:
                if not failure_notified:
                    failure = self._failure_record(
                        resolved_attempt,
                        provider_info=_provider_info(model),
                        record_scope=record_scope,
                        error=error,
                    )
                    failure_notified = True
                    await self._notify_failed(observer, failure)
                raise
            finally:
                if provider_iterator is not None:
                    await close_model_stream(provider_iterator)
            await self._notify_succeeded(
                observer,
                telemetry,
                ModelResponse(
                    text=response_text,
                    usage=usage,
                    raw_provider=_provider_info(model),
                ),
            )
            provider_succeeded = True
        finally:
            if budget_reservation is not None and not budget_reservation.is_settled:
                await _settle_budget_attempt(
                    budget_reservation,
                    usage if provider_succeeded else None,
                    model.budget_model_key,
                )
            if reservation is not None:
                reservation.release(
                    retain_spend=reservation.provider_started and not provider_succeeded,
                )
            if budget_token is not None:
                reset_active_budget_reservation(budget_token)

    async def stream(
        self,
        model: BaseLLM,
        request: ModelRequest,
        *,
        context: ModelInvocationContext,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Pin one policy decision for the complete stream and all fallbacks."""
        guided_request, guidance_evidence = self._apply_guidance(request, context)
        invocation_id = uuid4()
        if not self._is_fallback_model(model):
            delegate = self.stream_attempt(
                model,
                guided_request,
                invocation_id=invocation_id,
                operation="stream",
                prompt_ref=context.prompt_ref,
                prompt_version=context.prompt_version,
                parent_attempt_id=None,
                record_scope="provider_attempt",
                observer=self._observer,
                guidance_evidence=guidance_evidence,
            )
            try:
                async for event in delegate:
                    yield event
            finally:
                await delegate.aclose()
            return

        logical_attempt = self._attempt(
            model,
            invocation_id=invocation_id,
            operation="stream",
            prompt_ref=context.prompt_ref,
            prompt_version=context.prompt_version,
            parent_attempt_id=None,
            guidance_evidence=guidance_evidence,
        )
        executor = _GatewayFallbackProviderAttemptExecutor(self, logical_attempt, None)
        context_token = set_fallback_provider_attempt_executor(executor)
        delegate = self.stream_attempt(
            model,
            guided_request,
            invocation_id=invocation_id,
            operation="stream",
            prompt_ref=context.prompt_ref,
            prompt_version=context.prompt_version,
            parent_attempt_id=None,
            record_scope="logical_invocation",
            observer=self._observer,
            guidance_evidence=guidance_evidence,
            attempt=logical_attempt,
        )
        try:
            async for event in delegate:
                yield event
        finally:
            try:
                await delegate.aclose()
            finally:
                reset_fallback_provider_attempt_executor(context_token)

    async def invoke_tool_bound(
        self,
        adapter: ToolBoundModelAdapter,
        *,
        context: ModelInvocationContext,
    ) -> ModelInvocationResult:
        """Resolve guidance before a bound model may choose or sequence tools."""
        self._reject_policy_overrides(adapter.input_policy_keys())
        guidance_evidence = self._guidance_policy.resolve(context.origin)
        guidance = self._guidance_policy.apply(
            system=None,
            input_texts=adapter.input_texts(),
            evidence=guidance_evidence,
        )
        attempt = InvocationAttempt(
            invocation_id=uuid4(),
            attempt_id=uuid4(),
            operation="tool_bound",
            model_key=adapter.model_key,
            prompt_ref=context.prompt_ref,
            prompt_version=context.prompt_version,
            registration_hash=self._registration_hash,
            guidance_evidence=guidance_evidence,
        )
        captured_request = adapter.capture_request(guidance=guidance)
        await self._notify_started(
            self._observer,
            attempt,
            captured_request,
        )
        reservation: _GraphBudgetReservation | None = None
        budget_reservation: BudgetReservation | None = None
        budget_token: Token[BudgetReservation | None] | None = None
        provider_succeeded = False
        try:
            try:
                reservation = _preflight_graph_budget(captured_request, attempt.model_key)
                if (
                    get_active_budget_manager() is not None
                    and get_active_budget_reservation() is None
                ):
                    estimate = estimate_model_request_cost(
                        attempt.model_key,
                        adapter.provider_info.provider,
                        captured_request,
                    )
                    budget_reservation, budget_token = await _reserve_budget_cost(estimate)
                reservation.mark_provider_started()
                if budget_reservation is not None:
                    budget_reservation.mark_provider_started()
                response = await adapter.invoke_model_response(guidance=guidance)
                provider_succeeded = True
                await _settle_budget_attempt(
                    budget_reservation,
                    response.usage,
                    attempt.model_key,
                )
                telemetry = self._success_record(
                    attempt,
                    provider_info=adapter.provider_info,
                    record_scope="provider_attempt",
                    usage=response.usage,
                )
            except BaseException as error:
                if budget_reservation is not None and not budget_reservation.is_settled:
                    await _settle_budget_attempt(
                        budget_reservation,
                        None,
                        attempt.model_key,
                    )
                if reservation is not None:
                    reservation.release(retain_spend=reservation.provider_started)
                failure = self._failure_record(
                    attempt,
                    provider_info=adapter.provider_info,
                    record_scope="provider_attempt",
                    error=error,
                )
                await self._notify_failed(self._observer, failure)
                raise
            await self._notify_succeeded(self._observer, telemetry, response)
            return ModelInvocationResult(response=response, telemetry=telemetry)
        finally:
            if reservation is not None:
                reservation.release(
                    retain_spend=reservation.provider_started and not provider_succeeded,
                )
            if budget_reservation is not None and not budget_reservation.is_settled:
                await _settle_budget_attempt(
                    budget_reservation,
                    None,
                    attempt.model_key,
                )
            if budget_token is not None:
                reset_active_budget_reservation(budget_token)


__all__ = [
    "CompositeModelInvocationObserver",
    "FallbackProviderAttemptObserver",
    "InvocationAttempt",
    "InvocationOperation",
    "InvocationStatus",
    "ModelInvocationContext",
    "ModelInvocationGateway",
    "ModelInvocationObserver",
    "ModelInvocationResult",
    "RequiredModelInvocationObserver",
    "RunRecorderModelInvocationObserver",
    "SafeModelTelemetryRecord",
    "ToolBoundModelAdapter",
    "graph_run_budget_manager_for_classification",
]
