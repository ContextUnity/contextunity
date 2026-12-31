"""Router-owned boundary for normalized model invocation accounting.

Only gateway adapters may call a provider-facing ``BaseLLM`` method.  The
gateway deliberately returns provider content to its caller, while exposing a
separate closed telemetry record that cannot contain prompt, response, tool,
credential, or exception content.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from typing import ClassVar, Protocol, runtime_checkable
from uuid import UUID, uuid4

from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.agentic_guidance import (
    AgenticGuidanceEvidence,
    InvocationOrigin,
)
from contextunity.core.sdk.types import ClassificationRequest, ClassificationResult
from contextunity.core.types import WireValue
from pydantic import BaseModel, ConfigDict, Field

from ..observability.run_evidence import EvidenceHash
from ..observability.run_recorder_port import RunRecorder
from .agentic_guidance import AgenticGuidancePolicy
from .base import (
    BaseClassifier,
    BaseLLM,
    estimate_model_request_cost,
    validate_classifier_result,
)
from .base import (
    BaseModel as RouterModel,
)
from .budget import BudgetManager, get_active_budget_manager
from .gateway_transport import (
    SAFE_TELEMETRY_LABEL,
    AttemptPlan,
    GraphBudgetCensor,
    InvocationAttempt,
    InvocationOperation,
    InvocationRecordScope,
    InvocationStatus,
    ModelInvocationObserver,
    ModelInvocationResult,
    RequiredModelInvocationObserver,
    SafeModelTelemetryRecord,
    graph_run_budget_manager_for_censor,
    is_fail_closed_observer,
    notify_failed,
    notify_started,
    notify_succeeded,
    run_stream_attempt,
    run_unary_attempt,
)
from .pool_executor import ModelPoolCandidate, ModelPoolExecutor
from .retry_executor import RetryExecutor
from .types import (
    ModelCapability,
    ModelCapabilityError,
    ModelPoolStrategy,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ModelType,
    ProviderInfo,
    TextPart,
)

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
    prompt_ref: str | None = Field(default=None, pattern=SAFE_TELEMETRY_LABEL)
    prompt_version: str | None = Field(default=None, pattern=SAFE_TELEMETRY_LABEL)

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
        return any(is_fail_closed_observer(observer) for observer in self._observers)

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        for observer in self._observers:
            await notify_started(observer, attempt, request)

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        for observer in self._observers:
            await notify_succeeded(observer, record, response)

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        for observer in self._observers:
            await notify_failed(observer, record)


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


def _model_key(model: RouterModel) -> str:
    """Use the provider identity when present; preserve a bounded rejection key otherwise."""
    value = model.model_key
    return value or "router/unknown"


def _active_router_censor() -> GraphBudgetCensor | None:
    """Return the RouterCensor of the current run, or None outside a censored run."""
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_router_censor,
    )

    return get_active_router_censor()


def graph_run_budget_manager_for_classification(
    *,
    run_limit_micros: int | None,
    pool_id: str | None,
    pool_limit_micros: int | None,
    invocation_limit_micros: int | None,
) -> BudgetManager | None:
    """Create a per-call ledger backed by shared GraphRun and model-pool ledgers."""
    return graph_run_budget_manager_for_censor(
        _active_router_censor(),
        run_limit_micros=run_limit_micros,
        pool_id=pool_id,
        pool_limit_micros=pool_limit_micros,
        invocation_limit_micros=invocation_limit_micros,
    )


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
        retry_executor = RetryExecutor(sleep=asyncio.sleep, uniform=random.uniform)
        self._retry_executor = retry_executor
        self._pool_executor = ModelPoolExecutor(retry_executor)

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
        plan = AttemptPlan(
            attempt=resolved_attempt,
            request=request,
            provider_info=model.provider_info,
            record_scope=record_scope,
            settlement_model_key=model.budget_model_key,
            estimate_cost=lambda: model.estimate_cost(request),
            get_graph_censor=_active_router_censor,
        )
        return await run_unary_attempt(
            plan,
            observer,
            lambda: model.generate(request, retry_policy=retry_policy),
        )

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

        async def invoke() -> ModelInvocationResult:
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

        return await self._retry_executor.execute(
            model=model,
            operation=invoke,
            policy=policy,
        )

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

    async def generate_pool(
        self,
        candidates: Sequence[ModelPoolCandidate],
        request: ModelRequest,
        *,
        context: ModelInvocationContext,
        strategy: ModelPoolStrategy = "fallback",
        retry_policy: RetryPolicy | None = None,
        budget_manager: BudgetManager | None = None,
    ) -> ModelInvocationResult | Mapping[str, ModelInvocationResult | Exception]:
        """Execute native LLM candidates through the shared Router model pool."""
        guided_request, guidance_evidence = self._apply_guidance(request, context)
        required_modalities = guided_request.required_modalities()
        models: dict[str, BaseLLM] = {}
        for candidate in candidates:
            model = candidate.model
            if not isinstance(model, BaseLLM):
                raise ModelCapabilityError("Model pool candidate is not a native LLM")
            if not model.capabilities.supports(required_modalities):
                raise ModelCapabilityError(
                    "Model pool candidate does not support the request modalities",
                    provider_info=model.provider_info,
                )
            models[candidate.candidate_id] = model

        policy = retry_policy or RetryPolicy()
        single_attempt_policy = policy.model_copy(update={"max_attempts": 1})
        invocation_id = uuid4()

        async def invoke_candidate(candidate: ModelPoolCandidate) -> ModelInvocationResult:
            """Record and invoke one provider attempt owned by the shared pool."""
            model = models[candidate.candidate_id]
            invocation = await self._generate_attempt(
                model,
                guided_request,
                invocation_id=invocation_id,
                operation="generate",
                prompt_ref=context.prompt_ref,
                prompt_version=context.prompt_version,
                parent_attempt_id=None,
                record_scope="provider_attempt",
                observer=self._observer,
                retry_policy=single_attempt_policy,
                guidance_evidence=guidance_evidence,
            )
            return invocation

        active_budget = budget_manager or get_active_budget_manager()
        estimates: dict[str, int] = {}
        if active_budget is not None:
            for candidate in candidates:
                estimates[candidate.candidate_id] = models[candidate.candidate_id].estimate_cost(
                    guided_request
                )

        return await self._pool_executor.execute(
            candidates,
            strategy=strategy,
            retry_policy=policy,
            operation=invoke_candidate,
            budget_manager=active_budget,
            estimate_cost=(
                (lambda candidate: estimates[candidate.candidate_id])
                if active_budget is not None
                else None
            ),
        )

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
        provider_info = classifier.provider_info
        results: list[ClassificationResult] = []

        async def invoke() -> ModelResponse:
            classified = await classifier.classify_with_usage(
                request,
                retry_policy=single_attempt_policy,
            )
            results.append(classified.result)
            return ModelResponse(text="", usage=classified.usage, raw_provider=provider_info)

        plan = AttemptPlan(
            attempt=attempt,
            request=budget_request,
            provider_info=provider_info,
            record_scope="provider_attempt",
            settlement_model_key=classifier.budget_model_key,
            estimate_cost=lambda: classifier.estimate_cost(budget_request),
            preflight_model_key=classifier.budget_model_key,
            get_graph_censor=_active_router_censor,
        )
        _ = await run_unary_attempt(plan, observer, invoke, estimate_missing_usage=True)
        return validate_classifier_result(request, results[0])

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
        Structured-output fallback applies caller-owned guidance and the shared
        single-attempt accounting boundary. The pool executor owns retries and fallback.
        """
        if not request.options:
            return ClassificationResult(
                status="no_match",
                selected_option_id=None,
                reason_code="no_match",
            )

        from .classifier.fallback import (
            build_classification_model_request,
            parse_classification_model_response,
        )

        native_candidates = tuple(
            candidate
            for candidate in candidates
            if isinstance(candidate, BaseClassifier)
            and candidate.model_type is ModelType.CLASSIFIER
            and ModelCapability.CLASSIFICATION in candidate.model_capabilities
            and ModelCapability.STRUCTURED_OUTPUT not in candidate.model_capabilities
        )
        fallback_candidates: tuple[BaseLLM, ...] = tuple(
            candidate
            for candidate in candidates
            if isinstance(candidate, BaseLLM)
            and ModelCapability.STRUCTURED_OUTPUT in candidate.model_capabilities
        )
        if not native_candidates and not fallback_candidates:
            raise ModelCapabilityError("No candidate model supports classification")

        ordered_candidates = (*native_candidates, *fallback_candidates)
        pool_candidates: list[ModelPoolCandidate] = []
        models_by_candidate: dict[str, RouterModel] = {}
        invocation_ids: dict[str, UUID] = {}
        for index, candidate in enumerate(ordered_candidates):
            candidate_id = f"{index}:{_model_key(candidate)}"
            pool_candidates.append(ModelPoolCandidate(candidate_id=candidate_id, model=candidate))
            models_by_candidate[candidate_id] = candidate
            invocation_ids[candidate_id] = uuid4()

        policy = retry_policy or RetryPolicy()
        single_attempt_policy = policy.model_copy(update={"max_attempts": 1})
        budget_request = ModelRequest(parts=[TextPart(text=request.model_dump_json())])
        fallback_requests: dict[str, tuple[ModelRequest, AgenticGuidanceEvidence]] = {}

        async def invoke_candidate(candidate: ModelPoolCandidate) -> ClassificationResult:
            model = models_by_candidate[candidate.candidate_id]
            invocation_id = invocation_ids[candidate.candidate_id]
            if isinstance(model, BaseClassifier):
                return await self._classify_attempt(
                    model,
                    request,
                    budget_request,
                    invocation_id=invocation_id,
                    observer=self._observer,
                    retry_policy=single_attempt_policy,
                )

            if not isinstance(model, BaseLLM):
                raise ModelCapabilityError("Classification candidate has no supported model type")
            if context is None:
                raise ModelCapabilityError(
                    "Structured-output fallback requires caller-provided invocation context"
                )
            fallback = fallback_requests.get(candidate.candidate_id)
            if fallback is None:
                model_request = build_classification_model_request(
                    request,
                    provider_config=provider_config,
                )
                guided_request, guidance_evidence = self._apply_guidance(model_request, context)
                fallback = (guided_request, guidance_evidence)
                fallback_requests[candidate.candidate_id] = fallback
            guided_request, guidance_evidence = fallback
            invocation = await self._generate_attempt(
                model,
                guided_request,
                invocation_id=invocation_id,
                operation="generate",
                prompt_ref=context.prompt_ref,
                prompt_version=context.prompt_version,
                parent_attempt_id=None,
                record_scope="provider_attempt",
                observer=self._observer,
                retry_policy=single_attempt_policy,
                guidance_evidence=guidance_evidence,
            )
            return parse_classification_model_response(invocation.response)

        result = await self._pool_executor.execute(
            pool_candidates,
            strategy="fallback",
            retry_policy=policy,
            operation=invoke_candidate,
        )
        if isinstance(result, Mapping):
            raise ModelCapabilityError("Classification fallback returned multiple outcomes")
        return validate_classifier_result(request, result)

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
        """Stream one observed and budgeted provider attempt, planned on first iteration."""
        resolved_attempt = attempt or self._attempt(
            model,
            invocation_id=invocation_id,
            operation=operation,
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
            parent_attempt_id=parent_attempt_id,
            guidance_evidence=guidance_evidence,
        )
        plan = AttemptPlan(
            attempt=resolved_attempt,
            request=request,
            provider_info=model.provider_info,
            record_scope=record_scope,
            settlement_model_key=model.budget_model_key,
            estimate_cost=lambda: model.estimate_cost(request),
            get_graph_censor=_active_router_censor,
        )
        delegate = run_stream_attempt(plan, observer, lambda: model.stream(request))
        try:
            async for event in delegate:
                yield event
        finally:
            await delegate.aclose()

    async def stream(
        self,
        model: BaseLLM,
        request: ModelRequest,
        *,
        context: ModelInvocationContext,
    ) -> AsyncIterator[ModelStreamEvent]:
        """Pin one policy decision for the complete direct model stream."""
        guided_request, guidance_evidence = self._apply_guidance(request, context)
        invocation_id = uuid4()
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
        provider_info = adapter.provider_info
        plan = AttemptPlan(
            attempt=attempt,
            request=captured_request,
            provider_info=provider_info,
            record_scope="provider_attempt",
            settlement_model_key=attempt.model_key,
            estimate_cost=lambda: estimate_model_request_cost(
                attempt.model_key,
                provider_info.provider,
                captured_request,
            ),
            adopt_active_reservation=False,
            get_graph_censor=_active_router_censor,
        )
        return await run_unary_attempt(
            plan,
            self._observer,
            lambda: adapter.invoke_model_response(guidance=guidance),
            release_unrecorded_success=True,
            settle_before_failure_notice=True,
        )


__all__ = [
    "CompositeModelInvocationObserver",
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
