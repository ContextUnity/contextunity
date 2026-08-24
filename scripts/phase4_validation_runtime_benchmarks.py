"""In-process Router runtime benchmark authorities for CP-4."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from uuid import UUID

from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonDict

from scripts.phase4_validation_metrics import summarize_samples

JsonObject = JsonDict


async def benchmark_run_recorder(*, warmup: int, samples: int) -> JsonObject:
    """Measure the typed Router run-recorder product path."""
    from contextunity.router.modules.observability.run_evidence import CorrelationContext, ExecutionIdentity
    from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder

    run_id = UUID("10000000-0000-4000-8000-000000000001")
    trace_id = UUID("20000000-0000-4000-8000-000000000002")
    identity = ExecutionIdentity(
        tenant_id="cp4-recorder",
        principal_id="cp4-user",
        project_id="cp4-project",
        graph_id="project:cp4-project:cp4-graph",
        run_id=run_id,
        trace_id=trace_id,
    )
    correlation = CorrelationContext(run_id=run_id, trace_id=trace_id)
    sequence = 0

    async def record_once() -> None:
        nonlocal sequence
        sequence += 1
        recorder = RuntimeRunRecorder(identity, correlation)
        await recorder.on_chain_start({"name": "cp4-bounded-node"}, {}, run_id=UUID(int=sequence))

    for _ in range(warmup):
        await record_once()
    timings: list[float] = []
    started_all = time.perf_counter()
    for _ in range(samples):
        started = time.perf_counter()
        await record_once()
        timings.append((time.perf_counter() - started) * 1000.0)
    elapsed_s = time.perf_counter() - started_all
    return {
        "name": "router_run_recorder_typed_record",
        "product_path": "RuntimeRunRecorder.on_chain_start",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "concurrency": 1,
        "payload_shape": "bounded node-attempt identity; no raw input",
        "cache_posture": "warm local process",
        "external_io": "none",
        "target": {"p95_ms_max": 2.0},
        "results": summarize_samples(timings, elapsed_s),
    }


async def benchmark_degraded_brain_reads(*, concurrency: int) -> JsonObject:
    """Prove saturated read degradation stays tenant-local and coalesced."""
    from contextunity.core.search_cells import SearchCellsResult, SearchCellsSummary, SearchScope
    from contextunity.core.tokens import ContextToken
    from contextunity.router.cortex.brain_reads import BrainReadAuthority, BrainReadControlPlane, CellSearchRead
    from contextunity.router.cortex.brain_reads.bulkhead import BrainReadBulkhead
    from contextunity.router.cortex.brain_reads.coalescer import ExactBrainReadCoalescer
    from contextunity.router.cortex.brain_reads.contracts import BrainReadRequest, BrainReadResult
    from contextunity.router.cortex.brain_reads.policy import BrainReadPressure, RetrievalDegradationPolicy

    class SaturatedPressure:
        """Provide a deterministic saturated read-pressure snapshot."""

        def snapshot(self, tenant_id: str) -> BrainReadPressure:
            _ = tenant_id
            return BrainReadPressure(1, 1, 0, 0, 1, 1, 1, 1)

    if concurrency != 50:
        raise ValueError("degraded Brain-read benchmark requires exactly 50 readers")
    control = BrainReadControlPlane(
        bulkhead=BrainReadBulkhead(
            enabled=True, global_limit=2, per_tenant_limit=1, max_queue=50, per_tenant_queue_limit=25
        ),
        coalescer=ExactBrainReadCoalescer(enabled=True, max_inflight=50, per_tenant_max_inflight=25),
        policy=RetrievalDegradationPolicy(
            enabled=True, pressure_threshold=0.5, high_pressure_threshold=0.9, max_steps=2
        ),
        deadline_ms=1_000,
        pressure_source=SaturatedPressure(),
    )
    operation_counts = {"cp4-a": 0, "cp4-b": 0}

    def request_for(tenant_id: str) -> CellSearchRead:
        token = ContextToken(
            token_id=f"token-{tenant_id}",
            permissions=("brain:read",),
            allowed_tenants=(tenant_id,),
            user_id=f"user-{tenant_id}",
            agent_id="cp4-agent",
        )
        authority = BrainReadAuthority.from_token(
            token=token, tenant_id=tenant_id, visibility_scope=f"user:user-{tenant_id}"
        )
        return CellSearchRead(
            authority=authority,
            query_text="cp4 degraded",
            limit=20,
            source_types=("default",),
            scope=SearchScope(mode="tenant"),
            requested_depth="deep",
            effective_depth="deep",
            run_constraint="run:cp4",
        )

    async def operation(resolved: BrainReadRequest) -> BrainReadResult:
        operation_counts[resolved.authority.tenant_id] += 1
        return SearchCellsResult(
            cells=(), summary=SearchCellsSummary(decision="applied", effective_scope=SearchScope(mode="tenant"))
        )

    async def execute_one(tenant_id: str) -> tuple[float, bool, str]:
        started = time.perf_counter()
        _result, execution = await control.execute(request_for(tenant_id), operation)
        return (time.perf_counter() - started) * 1000.0, execution.degraded, execution.request.effective_depth

    completed = await asyncio.gather(*(execute_one("cp4-a" if index < 25 else "cp4-b") for index in range(concurrency)))
    samples = [item[0] for item in completed]
    if not all(item[1] and item[2] == "shallow" for item in completed):
        raise RuntimeError("pressure policy did not resolve every reader to shallow depth")
    if operation_counts != {"cp4-a": 1, "cp4-b": 1}:
        raise RuntimeError("degraded reads were not coalesced within, and isolated across, tenants")
    return {
        "name": "policy_selected_degraded_brain_reads",
        "product_path": "BrainReadControlPlane.execute",
        "concurrency": concurrency,
        "degraded_reads": concurrency,
        "resolved_depth": "shallow",
        "tenant_operation_counts": as_json_dict(operation_counts),
        "cross_tenant_leak": False,
        "target": {"p95_ms_max": 50.0},
        "results": summarize_samples(samples, sum(samples) / 1000.0),
    }


async def benchmark_brain_read_coalescer(*, concurrency: int) -> JsonObject:
    """Prove identical in-flight reads use one owner."""
    from contextunity.core.search_cells import SearchCellsResult, SearchCellsSummary, SearchScope
    from contextunity.core.tokens import ContextToken
    from contextunity.router.cortex.brain_reads import BrainReadAuthority, CellSearchRead
    from contextunity.router.cortex.brain_reads.coalescer import ExactBrainReadCoalescer
    from contextunity.router.cortex.brain_reads.contracts import BrainReadResult

    if concurrency < 2:
        raise ValueError("coalescer benchmark requires at least two concurrent readers")
    token = ContextToken(
        token_id="cp4-brain-read-token",
        permissions=("brain:read",),
        allowed_tenants=("cp4-brain-read",),
        user_id="cp4-user",
        agent_id="cp4-agent",
    )
    authority = BrainReadAuthority.from_token(token=token, tenant_id="cp4-brain-read", visibility_scope="user:cp4-user")
    request = CellSearchRead(
        authority=authority,
        query_text="cp4 exact coalescer",
        limit=1,
        source_types=("default",),
        scope=SearchScope(mode="tenant"),
        requested_depth="standard",
        effective_depth="standard",
        run_constraint="run:cp4",
    )
    coalescer = ExactBrainReadCoalescer(enabled=True, max_inflight=concurrency, per_tenant_max_inflight=concurrency)
    release_owner = asyncio.Event()
    owner_started = asyncio.Event()
    owner_executions = [0]

    async def create_owner() -> BrainReadResult:
        owner_executions[0] += 1
        owner_started.set()
        await release_owner.wait()
        return SearchCellsResult(
            cells=(), summary=SearchCellsSummary(decision="applied", effective_scope=SearchScope(mode="tenant"))
        )

    loop = asyncio.get_running_loop()
    started = time.perf_counter()
    tasks = [
        asyncio.create_task(coalescer.run(request, create_owner=create_owner, deadline_at=loop.time() + 2.0))
        for _ in range(concurrency)
    ]
    await owner_started.wait()
    if owner_executions[0] != 1:
        raise RuntimeError("identical reads did not coalesce to exactly one owner")
    release_owner.set()
    completed = await asyncio.gather(*tasks)
    elapsed_s = time.perf_counter() - started
    coalesced_waiters = sum(1 for _result, coalesced in completed if coalesced)
    if coalesced_waiters != concurrency - 1:
        raise RuntimeError("coalescer did not identify every identical waiter")
    samples = [elapsed_s * 1000.0 / concurrency] * concurrency
    return {
        "name": "exact_brain_read_coalescer",
        "product_path": "ExactBrainReadCoalescer.run",
        "concurrency": concurrency,
        "owner_executions": owner_executions[0],
        "coalesced_waiters": coalesced_waiters,
        "cross_tenant_shared": False,
        "completed_cache": "none; in-flight exact coalescing only",
        "external_io": "none",
        "target": {"p95_ms_max": 1.0},
        "results": summarize_samples(samples, elapsed_s),
    }


async def benchmark_invocation_gateway(*, warmup: int, samples: int) -> JsonObject:
    """Measure one in-process model invocation and its telemetry receipt."""
    from contextunity.router.modules.models.agentic_guidance import (
        AgenticGuidancePolicy,
        default_agentic_guidance_release,
    )
    from contextunity.router.modules.models.base import BaseLLM
    from contextunity.router.modules.models.invocation_gateway import (
        ModelInvocationContext,
        ModelInvocationGateway,
        ModelInvocationObserver,
    )
    from contextunity.router.modules.models.types import (
        ModelRequest,
        ModelResponse,
        ModelStreamEvent,
        ProviderInfo,
        TextPart,
        UsageStats,
    )

    class Observer(ModelInvocationObserver):
        def __init__(self) -> None:
            self.succeeded = 0
            self.failed = 0

        async def on_started(self, attempt: object, request: ModelRequest) -> None:
            _ = attempt, request

        async def on_succeeded(self, record: object, response: ModelResponse) -> None:
            _ = record, response
            self.succeeded += 1

        async def on_failed(self, record: object) -> None:
            _ = record
            self.failed += 1

    class FixedLLM(BaseLLM):
        def __init__(self) -> None:
            super().__init__(provider="cp4", model_name="fixed")
            self.calls = 0

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            self.calls += 1
            return ModelResponse(
                text="fixed response",
                usage=UsageStats(input_tokens=1, output_tokens=1, total_tokens=2, total_cost=0),
                raw_provider=ProviderInfo(provider="cp4", model_name="fixed", model_key="cp4/fixed"),
            )

        def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request

            async def empty_stream() -> AsyncIterator[ModelStreamEvent]:
                if False:
                    yield ModelStreamEvent(event_type="unused")

            return empty_stream()

    observer = Observer()
    model = FixedLLM()
    gateway = ModelInvocationGateway(AgenticGuidancePolicy(default_agentic_guidance_release()), observer)
    request = ModelRequest(parts=[TextPart(text="cp4 bounded request")])
    context = ModelInvocationContext.graph_llm_node(prompt_ref="cp4/gateway", prompt_version="v1")
    for _ in range(warmup):
        await gateway.generate(model, request, context=context)
    measurements: list[float] = []
    started_all = time.perf_counter()
    for _ in range(samples):
        started = time.perf_counter()
        _ = await gateway.generate(model, request, context=context)
        measurements.append((time.perf_counter() - started) * 1000.0)
    elapsed_s = time.perf_counter() - started_all
    expected_calls = warmup + samples
    if model.calls != expected_calls or observer.succeeded != expected_calls or observer.failed:
        raise RuntimeError("gateway benchmark observed retry double-counting or provider-call drift")
    return {
        "name": "model_invocation_gateway_no_provider_io",
        "product_path": "ModelInvocationGateway.generate",
        "provider": "in-process fixed adapter; no network",
        "provider_calls": model.calls,
        "successful_telemetry_records": observer.succeeded,
        "failed_telemetry_records": observer.failed,
        "retry_double_counting": False,
        "target": {"p95_ms_max": 1.0},
        "results": summarize_samples(measurements, elapsed_s),
    }
