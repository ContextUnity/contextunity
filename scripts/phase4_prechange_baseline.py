#!/usr/bin/env python3
"""Capture the reproducible Phase 4 pre-change performance bundle.

This characterizes inherited production components without changing product
behavior. It is intentionally a local SQLite/component lane, not PATH T or a
full-mesh benchmark.

Run from the monorepo root:

    uv run python scripts/phase4_prechange_baseline.py \
      --output docs/audit/phase4-prechange-baseline.json
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import logging
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.faults import fault_event
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token, verify_token_string
from contextunity.core.tokens import ContextToken

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]
type JsonObject = dict[str, JsonValue]

_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_OUTPUT = Path("docs/audit/phase4-prechange-baseline.json")
_PRODUCT_ROOTS = ("packages/", "services/", "extensions/")


def _run(*args: str) -> str:
    completed = subprocess.run(
        args,
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.rstrip()


def _percentile(ordered: Sequence[float], percentile: float) -> float:
    if not ordered:
        raise ValueError("cannot calculate a percentile without samples")
    index = max(0, min(len(ordered) - 1, int(len(ordered) * percentile) - 1))
    return ordered[index]


def _summary(samples: list[float], elapsed_s: float) -> JsonObject:
    ordered = sorted(samples)
    return {
        "mean_ms": round(statistics.fmean(samples), 6),
        "min_ms": round(ordered[0], 6),
        "p50_ms": round(_percentile(ordered, 0.50), 6),
        "p95_ms": round(_percentile(ordered, 0.95), 6),
        "p99_ms": round(_percentile(ordered, 0.99), 6),
        "max_ms": round(ordered[-1], 6),
        "throughput_ops_s": round(len(samples) / elapsed_s, 3),
        "raw_samples_ms": [round(sample, 6) for sample in samples],
    }


def _measure_sync(operation: Callable[[], object], count: int) -> tuple[list[float], float]:
    samples: list[float] = []
    started_all = time.perf_counter()
    for _ in range(count):
        started = time.perf_counter()
        _ = operation()
        samples.append((time.perf_counter() - started) * 1000.0)
    return samples, time.perf_counter() - started_all


async def _measure_async(
    operation: Callable[[], Awaitable[object]],
    count: int,
) -> tuple[list[float], float]:
    samples: list[float] = []
    started_all = time.perf_counter()
    for _ in range(count):
        started = time.perf_counter()
        _ = await operation()
        samples.append((time.perf_counter() - started) * 1000.0)
    return samples, time.perf_counter() - started_all


def _git_metadata() -> JsonObject:
    status_lines = [line for line in _run("git", "status", "--porcelain=v1").splitlines() if line]
    status_paths = [line[3:] for line in status_lines]
    product_dirty = [path for path in status_paths if path.startswith(_PRODUCT_ROOTS)]
    return {
        "commit": _run("git", "rev-parse", "HEAD"),
        "branch": _run("git", "branch", "--show-current"),
        "dirty_paths": list[JsonValue](status_paths),
        "product_runtime_dirty_paths": list[JsonValue](product_dirty),
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


def _environment_metadata() -> JsonObject:
    dependency_versions = {
        distribution.metadata["Name"]: distribution.version
        for distribution in importlib.metadata.distributions()
        if distribution.metadata["Name"]
    }
    memory_bytes = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    cpu_model = platform.processor()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    return {
        "captured_at": datetime.now(UTC).isoformat(),
        "os": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "cpu_model": cpu_model,
        "logical_cpu_count": os.cpu_count(),
        "memory_bytes": memory_bytes,
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
        "dependency_versions": dict(sorted(dependency_versions.items())),
    }


def _benchmark_auth(*, warmup: int, samples: int) -> JsonObject:
    backend = HmacBackend("phase4-baseline", "phase4-baseline-non-secret")
    token = ContextToken(
        token_id="phase4-baseline-token",
        permissions=("brain:read", "brain:write"),
        allowed_tenants=("phase4-baseline",),
        exp_unix=4_102_444_800.0,
        iat=1_700_000_000.0,
        user_id="phase4-baseline-user",
        agent_id="phase4-baseline-agent",
        provenance=("*phase4-baseline-user", ">phase4-baseline-agent"),
    )
    token_string = serialize_token(token, backend=backend)

    def verify() -> object:
        verified = verify_token_string(token_string, backend)
        if verified is None:
            raise RuntimeError("the inherited HMAC verification path rejected its own token")
        return verified

    for _ in range(warmup):
        _ = verify()
    timings, elapsed_s = _measure_sync(verify, samples)
    return {
        "name": "hmac_token_verify",
        "product_path": "contextunity.core.token_utils.verify_token_string -> HmacBackend.verify",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "concurrency": 1,
        "payload_bytes": len(token_string.encode("utf-8")),
        "cache_posture": "warm local process",
        "external_provider": "none",
        "results": _summary(timings, elapsed_s),
    }


def _trace_payload_bytes() -> int:
    payload = {
        "tenant_id": "phase4-baseline",
        "agent_id": "phase4-baseline-agent",
        "session_id": "phase4-baseline-session",
        "user_id": "phase4-baseline-user",
        "graph_name": "phase4-baseline-graph",
        "tool_calls": [{"tool": "baseline_tool", "status": "ok"}],
        "token_usage": {"input_tokens": 10, "output_tokens": 5},
        "timing_ms": 25,
        "security_flags": {},
        "metadata": {"graph_run_id": "phase4-baseline-run"},
        "provenance": ["phase4:prechange"],
    }
    return len(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))


async def _benchmark_traces(
    database_path: Path,
    *,
    warmup: int,
    samples: int,
    trace_rows: int,
) -> tuple[list[JsonObject], JsonObject]:
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    store = SqliteBrainStore(db_path=str(database_path), vector_dim=8)
    sequence = 0

    async def write_trace() -> object:
        nonlocal sequence
        sequence += 1
        return await store.log_trace(
            tenant_id="phase4-baseline",
            agent_id="phase4-baseline-agent",
            session_id="phase4-baseline-session",
            user_id="phase4-baseline-user",
            graph_name="phase4-baseline-graph",
            tool_calls=[{"tool": "baseline_tool", "status": "ok"}],
            token_usage={"input_tokens": 10, "output_tokens": 5},
            timing_ms=25,
            metadata={"graph_run_id": f"phase4-baseline-run-{sequence}"},
            provenance=["phase4:prechange"],
        )

    seed_batch = 100
    for start in range(0, trace_rows, seed_batch):
        await asyncio.gather(*(write_trace() for _ in range(min(seed_batch, trace_rows - start))))
    for _ in range(warmup):
        _ = await write_trace()
    write_timings, write_elapsed_s = await _measure_async(write_trace, samples)

    async def query_traces() -> object:
        rows = await store.get_traces(
            tenant_id="phase4-baseline",
            session_id="phase4-baseline-session",
            limit=100,
        )
        if len(rows) != 100:
            raise RuntimeError(f"expected 100 inherited trace rows, received {len(rows)}")
        return rows

    for _ in range(warmup):
        _ = await query_traces()
    query_timings, query_elapsed_s = await _measure_async(query_traces, samples)
    await store.close()

    with sqlite3.connect(database_path) as db:
        row_count = int(db.execute("SELECT COUNT(*) FROM event_journal").fetchone()[0])
        index_rows = db.execute("PRAGMA index_list(event_journal)").fetchall()
        indexes: list[JsonValue] = []
        for index_row in index_rows:
            index_name = str(index_row[1])
            columns = list[JsonValue](str(row[2]) for row in db.execute(f"PRAGMA index_info({index_name})").fetchall())
            indexes.append({"name": index_name, "columns": columns, "unique": bool(index_row[2])})
        journal_mode = str(db.execute("PRAGMA journal_mode").fetchone()[0])
        page_size = int(db.execute("PRAGMA page_size").fetchone()[0])

    common: JsonObject = {
        "warmup_iterations": warmup,
        "sample_count": samples,
        "concurrency": 1,
        "payload_bytes": _trace_payload_bytes(),
        "cache_posture": "warm local process and warm SQLite page cache",
        "external_provider": "none",
    }
    benchmarks: list[JsonObject] = [
        {
            "name": "sqlite_trace_write",
            "product_path": "SqliteBrainStore.log_trace -> event_journal",
            **common,
            "results": _summary(write_timings, write_elapsed_s),
        },
        {
            "name": "sqlite_trace_query_by_session",
            "product_path": "SqliteBrainStore.get_traces(session_id, limit=100)",
            **common,
            "results": _summary(query_timings, query_elapsed_s),
        },
    ]
    database: JsonObject = {
        "backend": "SQLite",
        "version": sqlite3.sqlite_version,
        "journal_mode": journal_mode,
        "page_size_bytes": page_size,
        "vector_dimension": 8,
        "table": "event_journal",
        "seed_rows_requested": trace_rows,
        "rows_after_measurement": row_count,
        "indexes": indexes,
    }
    return benchmarks, database


async def _benchmark_dlq(path: Path, *, warmup: int, samples: int) -> JsonObject:
    writer = LocalFileDlqWriter(path)
    event = fault_event(
        RuntimeError("phase4 pre-change benchmark"),
        event_type="phase4.baseline_fault",
        error_code="phase4.baseline_fault",
        tenant_id="phase4-baseline",
        graph_run_id="phase4-baseline-run",
        node_id="phase4-baseline-node",
        retryable=True,
        service="ContextRouter",
        component="phase4-prechange-baseline",
        phase=4,
        metadata={"contains_secret": False},
    )
    previous_disable = logging.root.manager.disable
    logging.disable(logging.WARNING)
    try:
        for _ in range(warmup):
            await writer.write(event)
        await writer.clear()
        timings, elapsed_s = await _measure_async(lambda: writer.write(event), samples)
    finally:
        logging.disable(previous_disable)
    replay_count = 0
    async for _ in writer.replay():
        replay_count += 1
    if replay_count != samples:
        raise RuntimeError(f"expected {samples} replayable DLQ events, received {replay_count}")
    payload_bytes = len((json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
    return {
        "name": "local_file_dlq_write",
        "product_path": "LocalFileDlqWriter.write -> append-only JSONL",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "concurrency": 1,
        "payload_bytes": payload_bytes,
        "cache_posture": "warm local process; append target cleared after warmup",
        "external_provider": "none",
        "replayable_rows": replay_count,
        "results": _summary(timings, elapsed_s),
    }


async def capture(*, warmup: int, samples: int, trace_rows: int) -> JsonObject:
    with tempfile.TemporaryDirectory(prefix="contextunity-phase4-baseline-") as temporary:
        temp_path = Path(temporary)
        trace_benchmarks, database = await _benchmark_traces(
            temp_path / "brain.sqlite3",
            warmup=warmup,
            samples=samples,
            trace_rows=trace_rows,
        )
        dlq_benchmark = await _benchmark_dlq(
            temp_path / "dlq0.jsonl",
            warmup=warmup,
            samples=samples,
        )
    return {
        "schema": "contextunity.phase4-prechange-baseline.v1",
        "lane": "unit/local SQLite component characterization",
        "comparable_scope": "inherited HMAC verify, Brain trace storage/query, and DLQ-0 local write",
        "not_proven": ["PATH L supervisor", "PATH T Postgres/Temporal", "Compose E2E", "external providers"],
        "source": _git_metadata(),
        "environment": _environment_metadata(),
        "effective_non_secret_config": {
            "redis_enabled": False,
            "database_backend": "SQLite temporary database",
            "vector_dimension": 8,
            "external_providers": "disabled",
            "auth_fixture": "synthetic local HMAC; fixed non-secret benchmark key",
        },
        "database": database,
        "benchmarks": [
            _benchmark_auth(warmup=warmup, samples=samples),
            *trace_benchmarks,
            dlq_benchmark,
        ],
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=_DEFAULT_OUTPUT)
    parser.add_argument("--warmup", type=int, default=50)
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--trace-rows", type=int, default=2_000)
    args = parser.parse_args()
    if args.warmup < 1 or args.samples < 2 or args.trace_rows < 100:
        parser.error("require --warmup >= 1, --samples >= 2, and --trace-rows >= 100")
    return args


def main() -> None:
    args = _parse_args()
    bundle = asyncio.run(capture(warmup=args.warmup, samples=args.samples, trace_rows=args.trace_rows))
    serialized = json.dumps(bundle, indent=2, sort_keys=True) + "\n"
    output = args.output if args.output.is_absolute() else _ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(serialized, encoding="utf-8")
    print(output if args.output.is_absolute() else output.relative_to(_ROOT))


if __name__ == "__main__":
    main()
