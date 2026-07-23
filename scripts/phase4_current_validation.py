#!/usr/bin/env python3
"""Capture the current CP-4 validation bundle without reviving legacy owners."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from contextunity.core.narrowing import as_float, as_json_dict, as_json_dict_list, as_str
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, JsonValue

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVED = ROOT / "docs/audit/phase4-prechange-baseline.json"
DEFAULT_OUTPUT = ROOT / "docs/audit/phase4-current-validation.json"
FROZEN_ARTIFACT_SHA256 = "101372a414a747bd3ee75fb4ccd748de245d121decf47adfb127c868b90bc16b"
FROZEN_HARNESS_SHA256 = "7b0571b946e6fbad4d46b1c9e3c21f82eb0a47e9a9895178287fe1c8d4524d52"
CORE_SOURCE = Path("packages/core/src/contextunity/core")
GATE_IDS = tuple([f"CP4A-G{index:02d}" for index in range(1, 15)] + [f"CP4B-G{index:02d}" for index in range(1, 12)])

JsonObject = JsonDict


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(*argv: str) -> str:
    completed = subprocess.run(argv, cwd=ROOT, check=True, capture_output=True, text=True)
    return completed.stdout.rstrip()


def _load_json(path: Path) -> JsonObject:
    payload = as_json_dict(json_loads(path.read_text(encoding="utf-8")))
    if not payload:
        raise ValueError(f"{path} must contain a non-empty JSON object")
    return payload


def validate_archived_baseline(path: Path = DEFAULT_ARCHIVED) -> JsonObject:
    artifact_sha256 = sha256_file(path)
    if path.resolve() == DEFAULT_ARCHIVED.resolve() and artifact_sha256 != FROZEN_ARTIFACT_SHA256:
        raise ValueError("frozen baseline artifact SHA-256 does not match the CP-4 identity")
    payload = _load_json(path)
    if payload.get("schema") != "contextunity.phase4-prechange-baseline.v1":
        raise ValueError("unsupported archived baseline schema")
    source = as_json_dict(payload.get("source"))
    if not source:
        raise ValueError("archived baseline source metadata is missing")
    harness_sha256 = as_str(source.get("harness_sha256"))
    if harness_sha256 != FROZEN_HARNESS_SHA256:
        raise ValueError("archived baseline harness SHA-256 is not the frozen dirty harness")
    if source.get("product_runtime_dirty_paths") != []:
        raise ValueError("archived Core source cannot be reconstructed from its commit")
    return {
        "artifact_sha256": artifact_sha256,
        "commit": as_str(source.get("commit")),
        "harness_sha256": harness_sha256,
        "legacy_trace_comparison": "non-comparable",
        "legacy_dlq_comparison": "non-comparable",
    }


def _hash_named_blobs(blobs: Iterable[tuple[str, bytes]]) -> str:
    digest = hashlib.sha256()
    for name, content in sorted(blobs):
        encoded_name = name.encode("utf-8")
        digest.update(len(encoded_name).to_bytes(8, "big"))
        digest.update(encoded_name)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def working_tree_hash(relative_root: Path = CORE_SOURCE) -> str:
    root = ROOT / relative_root
    return _hash_named_blobs(
        (path.relative_to(ROOT).as_posix(), path.read_bytes()) for path in root.rglob("*.py") if path.is_file()
    )


def commit_tree_hash(commit: str, relative_root: Path = CORE_SOURCE) -> str:
    listing = _run("git", "ls-tree", "-r", "--name-only", commit, "--", relative_root.as_posix())
    paths = [line for line in listing.splitlines() if line.endswith(".py")]
    if not paths:
        raise ValueError(f"no Core Python sources found at baseline commit {commit}")
    return _hash_named_blobs(
        (path, subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, check=True, capture_output=True).stdout)
        for path in paths
    )


def _dependency_fingerprint() -> str:
    versions = sorted(
        (distribution.metadata["Name"], distribution.version)
        for distribution in importlib.metadata.distributions()
        if distribution.metadata["Name"]
    )
    return hashlib.sha256(json.dumps(versions, separators=(",", ":")).encode()).hexdigest()


def _environment_dimensions() -> JsonObject:
    return {
        "os": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "cpu_model": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "memory_bytes": os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"),
        "sqlite": sqlite3.sqlite_version,
    }


def _stable_hash(value: JsonValue) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _percentile(ordered: list[float], percentile: float) -> float:
    if not ordered:
        raise ValueError("cannot calculate percentile without samples")
    index = max(0, min(len(ordered) - 1, int(len(ordered) * percentile) - 1))
    return ordered[index]


def _summary(samples: list[float], elapsed_s: float) -> JsonObject:
    ordered = sorted(samples)
    raw_samples: list[JsonValue] = [round(sample, 6) for sample in samples]
    return {
        "mean_ms": round(statistics.fmean(samples), 6),
        "min_ms": round(ordered[0], 6),
        "p50_ms": round(_percentile(ordered, 0.50), 6),
        "p95_ms": round(_percentile(ordered, 0.95), 6),
        "p99_ms": round(_percentile(ordered, 0.99), 6),
        "max_ms": round(ordered[-1], 6),
        "throughput_ops_s": round(len(samples) / elapsed_s, 3),
        "raw_samples_ms": raw_samples,
    }


async def benchmark_run_recorder(*, warmup: int, samples: int) -> JsonObject:
    from contextunity.router.modules.observability.run_evidence import (
        CorrelationContext,
        ExecutionIdentity,
    )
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
        await recorder.on_chain_start(
            {"name": "cp4-bounded-node"},
            {},
            run_id=UUID(int=sequence),
        )

    for _ in range(warmup):
        await record_once()
    timings: list[float] = []
    started_all = time.perf_counter()
    for _ in range(samples):
        started = time.perf_counter()
        await record_once()
        timings.append((time.perf_counter() - started) * 1000.0)
    elapsed_s = time.perf_counter() - started_all
    target: JsonObject = {"p95_ms_max": 2.0}
    return {
        "name": "router_run_recorder_typed_record",
        "product_path": "RuntimeRunRecorder.on_chain_start",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "concurrency": 1,
        "payload_shape": "bounded node-attempt identity; no raw input",
        "cache_posture": "warm local process",
        "external_io": "none",
        "target": target,
        "results": _summary(timings, elapsed_s),
    }


def _terminal_trace(*, trace_id: str, graph_run_id: str) -> JsonObject:
    trace: JsonObject = {
        "schema_version": "contextunity.execution-trace/v2",
        "trace_id": trace_id,
        "graph_run_id": graph_run_id,
        "tenant_id": "cp4-terminal",
        "agent_id": "router-agent",
        "session_id": "cp4-session",
        "user_id": "cp4-user",
        "project_id": "cp4-project",
        "graph_name": "cp4-graph",
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 25,
        "steps": list[JsonValue](),
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": list[JsonValue](),
        "provenance": list[JsonValue](["router:terminal"]),
        "security_flags": list[JsonValue](),
        "control_evidence": {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 1,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": list[JsonValue](),
            "invalid_contribution_refs": list[JsonValue](),
            "fault_refs": list[JsonValue](),
            "effect_receipt_refs": list[JsonValue](),
            "effect_receipts": list[JsonValue](),
        },
    }
    trace["digest"] = hashlib.sha256(
        json.dumps(trace, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return trace


async def benchmark_degraded_brain_reads(*, concurrency: int) -> JsonObject:
    from contextunity.core.search_cells import SearchCellsResult, SearchCellsSummary, SearchScope
    from contextunity.core.tokens import ContextToken
    from contextunity.router.cortex.brain_reads import (
        BrainReadAuthority,
        BrainReadControlPlane,
        CellSearchRead,
    )
    from contextunity.router.cortex.brain_reads.bulkhead import BrainReadBulkhead
    from contextunity.router.cortex.brain_reads.coalescer import ExactBrainReadCoalescer
    from contextunity.router.cortex.brain_reads.contracts import BrainReadRequest, BrainReadResult
    from contextunity.router.cortex.brain_reads.policy import (
        BrainReadPressure,
        RetrievalDegradationPolicy,
    )

    class _SaturatedPressure:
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
        pressure_source=_SaturatedPressure(),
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
            cells=(),
            summary=SearchCellsSummary(decision="applied", effective_scope=SearchScope(mode="tenant")),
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
        "results": _summary(samples, sum(samples) / 1000.0),
    }


async def benchmark_brain_read_coalescer(*, concurrency: int) -> JsonObject:
    from contextunity.core.search_cells import SearchCellsResult, SearchCellsSummary, SearchScope
    from contextunity.core.tokens import ContextToken
    from contextunity.router.cortex.brain_reads import (
        BrainReadAuthority,
        CellSearchRead,
    )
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
            cells=(),
            summary=SearchCellsSummary(decision="applied", effective_scope=SearchScope(mode="tenant")),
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
    per_read_ms = elapsed_s * 1000.0 / concurrency
    samples = [per_read_ms] * concurrency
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
        "results": _summary(samples, elapsed_s),
    }


async def benchmark_invocation_gateway(*, warmup: int, samples: int) -> JsonObject:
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

    class _Observer(ModelInvocationObserver):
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

    class _FixedLLM(BaseLLM):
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

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            if False:
                yield None  # type: ignore[misc]

    observer = _Observer()
    model = _FixedLLM()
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
        "results": _summary(measurements, elapsed_s),
    }


async def benchmark_postgres_terminal_finalization(*, dsn: str | None, warmup: int, samples: int) -> JsonObject:
    name = "execution_trace_terminal_finalization_postgres"
    if not dsn:
        return {
            "name": name,
            "status": "required-live-dsn-unavailable",
            "passed": False,
            "target": {"p95_ms_max": 5.0},
        }
    from contextunity.brain.storage.postgres import PostgresBrainStore
    from psycopg import AsyncConnection, sql

    schema = f"cp4_trace_bench_{uuid4().hex}"
    store = PostgresBrainStore(dsn=dsn, schema=schema, pool_min_size=1, pool_max_size=2)
    await store.ensure_schema()
    measurements: list[float] = []
    created = 0
    try:
        for index in range(warmup + samples):
            trace = _terminal_trace(trace_id=str(uuid4()), graph_run_id=str(uuid4()))
            started = time.perf_counter()
            receipt = await store.finalize_execution_trace(terminal_trace=trace)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            if receipt.get("outcome") != "created":
                raise RuntimeError("PostgreSQL terminal finalization did not create exactly one row")
            created += 1
            if index >= warmup:
                measurements.append(elapsed_ms)
    finally:
        await store.close()
        admin = await AsyncConnection.connect(dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        finally:
            await admin.close()
    results = _summary(measurements, sum(measurements) / 1000.0)
    p95 = as_float(results.get("p95_ms"))
    return {
        "name": name,
        "status": "measured",
        "passed": p95 <= 5.0,
        "product_path": "PostgresBrainStore.finalize_execution_trace",
        "database_backend": "live PostgreSQL isolated schema",
        "schema_cleanup": "DROP SCHEMA CASCADE completed",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "created_rows": created,
        "writes_per_run": 1,
        "target": {"p95_ms_max": 5.0},
        "results": results,
    }


async def benchmark_terminal_finalization(*, warmup: int, samples: int, trace_rows: int) -> JsonObject:
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    if trace_rows < 1:
        raise ValueError("trace_rows must be positive")
    with tempfile.TemporaryDirectory(prefix="contextunity-cp4-traces-") as temporary:
        store = SqliteBrainStore(db_path=str(Path(temporary) / "brain.sqlite3"), vector_dim=8)
        try:
            for index in range(trace_rows):
                trace = _terminal_trace(
                    trace_id=str(UUID(int=index + 1)),
                    graph_run_id=f"cp4-seeded-{index}",
                )
                receipt = await store.finalize_execution_trace(terminal_trace=trace)
                if receipt.get("outcome") != "created":
                    raise RuntimeError("terminal trace seed did not create a trace")
            duplicate_trace = _terminal_trace(
                trace_id="00000000-0000-4000-8000-000000000001",
                graph_run_id="cp4-duplicate-run",
            )
            created = await store.finalize_execution_trace(terminal_trace=duplicate_trace)
            if created.get("outcome") != "created":
                raise RuntimeError("duplicate benchmark setup did not create a trace")
            for _ in range(warmup):
                warmup_receipt = await store.finalize_execution_trace(terminal_trace=duplicate_trace)
                if warmup_receipt.get("outcome") != "duplicate":
                    raise RuntimeError("terminal trace warmup did not use the duplicate path")
            samples_ms: list[float] = []
            started_all = time.perf_counter()
            duplicate_outcome = ""
            for _ in range(samples):
                started = time.perf_counter()
                receipt = await store.finalize_execution_trace(terminal_trace=duplicate_trace)
                samples_ms.append((time.perf_counter() - started) * 1000.0)
                duplicate_outcome = as_str(receipt.get("outcome"))
            elapsed_s = time.perf_counter() - started_all
            with store.get_sqlite_connection() as db:
                index_names = {as_str(row[1]) for row in db.execute("PRAGMA index_list(execution_traces)")}
        finally:
            await store.close()
    if duplicate_outcome != "duplicate" or "idx_execution_traces_run" not in index_names:
        raise RuntimeError("terminal finalization did not use the indexed duplicate path")
    target: JsonObject = {"p95_ms_max": 20.0}
    return {
        "name": "execution_trace_terminal_finalization_duplicate",
        "product_path": "SqliteBrainStore.finalize_execution_trace",
        "seed_rows": trace_rows,
        "duplicate_outcome": duplicate_outcome,
        "index": "idx_execution_traces_run",
        "database_backend": "temporary SQLite; PostgreSQL/RLS receipt remains required",
        "external_io": "none",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "target": target,
        "results": _summary(samples_ms, elapsed_s),
    }


def benchmark_fault_spool_replay(*, occurrences: int) -> JsonObject:
    from contextunity.core.sdk.clients.router.fault_spool_models import FaultSpoolAcknowledgement
    from contextunity.core.udb import FaultOccurrence, UdbComparisonKey
    from contextunity.router.core.config.fault_spool import FaultSpoolConfig
    from contextunity.router.cortex.fault_spool_store import FaultSpool, FaultSpoolOccurrenceDelivery

    if occurrences < 1:
        raise ValueError("occurrences must be positive")
    comparison_key = UdbComparisonKey(
        tenant_id="cp4-fault-spool",
        operation_kind="brain_search",
        subject_ref="brain:search",
        capability_class="brain:search",
    )
    with tempfile.TemporaryDirectory(prefix="contextunity-cp4-fault-spool-") as temporary:
        spool = FaultSpool(
            FaultSpoolConfig(
                root=Path(temporary) / "spool",
                writer_lease_seconds=30,
                retry_backoff_seconds=0,
            )
        )
        deliveries: list[FaultSpoolOccurrenceDelivery] = []
        for index in range(occurrences):
            occurrence_id = UUID(int=index + 1)
            delivery = FaultSpoolOccurrenceDelivery(
                occurrence=FaultOccurrence(
                    occurrence_id=occurrence_id,
                    tenant_id="cp4-fault-spool",
                    producer_id="router:cp4",
                    idempotency_key=str(occurrence_id),
                    fingerprint_version="contextunity.udb-fingerprint/v1",
                    fingerprint="a" * 64,
                    fault_class="upstream_fault",
                    operation_kind="brain_search",
                    fault_code="brain.search.unavailable",
                    comparison_key=comparison_key,
                )
            )
            deliveries.append(delivery)
            spool.append(delivery)
        duplicate_record = spool.append(deliveries[0])
        duplicate_created = spool.status().pending_count != occurrences
        if not spool.acquire_replay_lease("cp4-replayer"):
            raise RuntimeError("could not acquire the local FaultSpool replay lease")
        replay_samples: list[float] = []
        replayed = 0
        started_all = time.perf_counter()
        while replayed < occurrences:
            claims = spool.claim_batch("cp4-replayer", limit=min(100, occurrences - replayed))
            if not claims:
                raise RuntimeError("FaultSpool replay stopped before all occurrences were claimed")
            for claim in claims:
                started = time.perf_counter()
                spool.acknowledge(
                    claim,
                    FaultSpoolAcknowledgement(
                        case_id=uuid4(),
                        case_revision=1,
                        acknowledged_at=datetime.now(UTC),
                    ),
                )
                replay_samples.append((time.perf_counter() - started) * 1000.0)
                replayed += 1
        elapsed_s = time.perf_counter() - started_all
        status = spool.status()
        if status.replayed_count != occurrences or duplicate_record.idempotency_key != deliveries[0].idempotency_key:
            raise RuntimeError("FaultSpool replay/idempotency validation failed")
    throughput_min = round(occurrences / elapsed_s * 60.0, 3)
    results = _summary(replay_samples, elapsed_s)
    results["throughput_occurrences_min"] = throughput_min
    target: JsonObject = {"throughput_occurrences_min_min": 1_000}
    return {
        "name": "fault_spool_occurrence_replay",
        "product_path": "FaultSpool.claim_batch -> acknowledge",
        "seeded_occurrences": occurrences,
        "replayed_occurrences": replayed,
        "duplicate_append_created_record": duplicate_created,
        "idempotency_key": "FaultOccurrence.idempotency_key",
        "database_backend": "temporary SQLite FaultSpool",
        "external_io": "none",
        "target": target,
        "results": results,
    }


def compare_hmac(
    *,
    baseline_p95_ms: float,
    current_p95_ms: float,
    baseline_fingerprint: Mapping[str, str],
    current_fingerprint: Mapping[str, str],
) -> JsonObject:
    dimensions = sorted(set(baseline_fingerprint) | set(current_fingerprint))
    mismatched = [
        dimension
        for dimension in dimensions
        if baseline_fingerprint.get(dimension) != current_fingerprint.get(dimension)
    ]
    mismatch_values: list[JsonValue] = [dimension for dimension in mismatched]
    if mismatched:
        return {"status": "non-comparable", "mismatched_dimensions": mismatch_values}
    relative_change = round(((current_p95_ms / baseline_p95_ms) - 1.0) * 100.0, 6)
    return {
        "status": "pass" if relative_change <= 15.0 else "fail",
        "relative_change_percent": relative_change,
        "threshold_percent": 15.0,
        "mismatched_dimensions": list[JsonValue](),
    }


class GateReceiptRegistry:
    def __init__(self, gate_ids: Iterable[str]) -> None:
        self._gate_ids = tuple(gate_ids)
        if len(set(self._gate_ids)) != len(self._gate_ids):
            raise ValueError("gate registry contains duplicate IDs")
        self._receipts: dict[str, JsonObject] = {}

    def record(self, gate_id: str, *, status: str, evidence: list[str]) -> None:
        if gate_id not in self._gate_ids:
            raise ValueError(f"unknown gate {gate_id}")
        if gate_id in self._receipts:
            raise ValueError(f"gate {gate_id} must be recorded exactly once")
        if status not in {"pass", "fail", "blocked"} or not evidence:
            raise ValueError("gate receipt requires a closed status and evidence")
        evidence_values: list[JsonValue] = [item for item in evidence]
        self._receipts[gate_id] = {
            "gate_id": gate_id,
            "status": status,
            "evidence": evidence_values,
        }

    def finalize(self) -> list[JsonObject]:
        missing = [gate_id for gate_id in self._gate_ids if gate_id not in self._receipts]
        if missing:
            raise ValueError(f"missing gate receipts: {', '.join(missing)}")
        return [self._receipts[gate_id] for gate_id in self._gate_ids]


def _run_frozen_hmac(*, warmup: int, samples: int) -> JsonObject:
    path = ROOT / "scripts/phase4_prechange_baseline.py"
    if sha256_file(path) != FROZEN_HARNESS_SHA256:
        raise ValueError("local frozen harness bytes do not match archived source.harness_sha256")
    program = (
        "import json,runpy;"
        f"m=runpy.run_path({str(path)!r});"
        f"print(json.dumps(m['_benchmark_auth'](warmup={warmup},samples={samples})))"
    )
    return as_json_dict(json_loads(_run(sys.executable, "-c", program)))


def _archived_hmac(payload: JsonObject) -> JsonObject:
    for benchmark in as_json_dict_list(payload.get("benchmarks")):
        if benchmark.get("name") == "hmac_token_verify":
            return benchmark
    raise ValueError("archived HMAC benchmark is missing")


async def capture(*, archived_path: Path, seed: int, warmup: int, samples: int) -> JsonObject:
    identity = validate_archived_baseline(archived_path)
    archived = _load_json(archived_path)
    archived_hmac = _archived_hmac(archived)
    current_hmac = _run_frozen_hmac(warmup=warmup, samples=samples)
    commit = as_str(identity.get("commit"))
    if not commit:
        raise ValueError("archived baseline commit is missing")
    workload: JsonObject = {
        "name": "hmac_token_verify",
        "warmup": warmup,
        "samples": samples,
        "concurrency": current_hmac["concurrency"],
        "payload_bytes": current_hmac["payload_bytes"],
        "seed": seed,
    }
    archived_environment = as_json_dict(archived.get("environment"))
    baseline_fingerprint: dict[str, str] = {
        "core_source": commit_tree_hash(commit),
        "python": _stable_hash(archived_environment.get("python")),
        "dependencies": _stable_hash(archived_environment.get("dependency_versions")),
        "environment": _stable_hash({key: archived_environment.get(key) for key in _environment_dimensions()}),
        "workload": _stable_hash(
            {
                "name": archived_hmac.get("name"),
                "warmup": archived_hmac.get("warmup_iterations"),
                "samples": archived_hmac.get("sample_count"),
                "concurrency": archived_hmac.get("concurrency"),
                "payload_bytes": archived_hmac.get("payload_bytes"),
                "seed": seed,
            }
        ),
    }
    current_fingerprint: dict[str, str] = {
        "core_source": working_tree_hash(),
        "python": _stable_hash(sys.version),
        "dependencies": _dependency_fingerprint(),
        "environment": _stable_hash(_environment_dimensions()),
        "workload": _stable_hash(workload),
    }
    comparison = compare_hmac(
        baseline_p95_ms=as_float(as_json_dict(archived_hmac.get("results")).get("p95_ms")),
        current_p95_ms=as_float(as_json_dict(current_hmac.get("results")).get("p95_ms")),
        baseline_fingerprint=baseline_fingerprint,
        current_fingerprint=current_fingerprint,
    )
    comparison_policy: JsonObject = {
        "hmac": "relative only when every fingerprint dimension matches",
        "legacy_trace": "non-comparable",
        "legacy_dlq": "non-comparable",
    }
    hmac_result: JsonObject = {
        "baseline_p95_ms": as_float(as_json_dict(archived_hmac.get("results")).get("p95_ms")),
        "current": current_hmac,
        "baseline_fingerprint": dict[str, JsonValue](baseline_fingerprint),
        "current_fingerprint": dict[str, JsonValue](current_fingerprint),
        "comparison": comparison,
    }
    current_benchmarks: list[JsonValue] = [
        await benchmark_run_recorder(warmup=warmup, samples=samples),
        await benchmark_invocation_gateway(warmup=warmup, samples=samples),
        await benchmark_brain_read_coalescer(concurrency=50),
        await benchmark_degraded_brain_reads(concurrency=50),
        await benchmark_terminal_finalization(warmup=warmup, samples=samples, trace_rows=10_000),
        await benchmark_postgres_terminal_finalization(
            dsn=os.environ.get("BRAIN_TEST_DSN"), warmup=warmup, samples=samples
        ),
        benchmark_fault_spool_replay(occurrences=max(1_000, samples)),
    ]
    gate_ids: list[JsonValue] = [gate_id for gate_id in GATE_IDS]
    gate_registry: JsonObject = {
        "expected_ids": gate_ids,
        "receipts": list[JsonValue](),
        "status": "pending-owner-commands",
    }
    return {
        "schema": "contextunity.phase4-current-validation.v1",
        "captured_at": datetime.now(UTC).isoformat(),
        "seed": seed,
        "archived_baseline": identity,
        "comparison_policy": comparison_policy,
        "hmac": hmac_result,
        "gate_registry": gate_registry,
        "current_benchmarks": current_benchmarks,
        "blockers": list[JsonValue](
            ["current canonical benchmark lanes and 25 owner-command receipts are not yet captured"]
        ),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archived", type=Path, default=DEFAULT_ARCHIVED)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=44)
    parser.add_argument("--warmup", type=int, default=50)
    parser.add_argument("--samples", type=int, default=500)
    args = parser.parse_args()
    if args.warmup < 1 or args.samples < 2:
        parser.error("require --warmup >= 1 and --samples >= 2")
    return args


def main() -> None:
    args = _parse_args()
    archived = args.archived if args.archived.is_absolute() else ROOT / args.archived
    output = args.output if args.output.is_absolute() else ROOT / args.output
    payload = asyncio.run(capture(archived_path=archived, seed=args.seed, warmup=args.warmup, samples=args.samples))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(output if args.output.is_absolute() else output.relative_to(ROOT))


if __name__ == "__main__":
    main()
