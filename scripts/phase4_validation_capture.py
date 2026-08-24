"""CP-4 receipt composition and frozen-HMAC capture orchestration."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from datetime import UTC, datetime

from contextunity.core.narrowing import as_float, as_json_dict, as_json_dict_list, as_str
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, JsonValue

from scripts.phase4_validation_baseline import (
    DEFAULT_ARCHIVED,
    FROZEN_HARNESS_SHA256,
    ROOT,
    load_json,
    sha256_file,
    validate_archived_baseline,
)
from scripts.phase4_validation_fault_benchmark import benchmark_fault_spool_replay
from scripts.phase4_validation_fingerprints import (
    commit_tree_hash,
    compare_hmac,
    dependency_fingerprint,
    environment_dimensions,
    run_command,
    stable_hash,
    working_tree_hash,
)
from scripts.phase4_validation_runtime_benchmarks import (
    benchmark_brain_read_coalescer,
    benchmark_degraded_brain_reads,
    benchmark_invocation_gateway,
    benchmark_run_recorder,
)
from scripts.phase4_validation_storage_benchmarks import (
    benchmark_postgres_terminal_finalization,
    benchmark_terminal_finalization,
)

JsonObject = JsonDict
GATE_IDS = tuple([f"CP4A-G{index:02d}" for index in range(1, 15)] + [f"CP4B-G{index:02d}" for index in range(1, 12)])


class GateReceiptRegistry:
    """Require one evidence-backed closed receipt for each named gate."""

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
        self._receipts[gate_id] = {"gate_id": gate_id, "status": status, "evidence": list[JsonValue](evidence)}

    def finalize(self) -> list[JsonObject]:
        missing = [gate_id for gate_id in self._gate_ids if gate_id not in self._receipts]
        if missing:
            raise ValueError(f"missing gate receipts: {', '.join(missing)}")
        return [self._receipts[gate_id] for gate_id in self._gate_ids]


def run_frozen_hmac(*, warmup: int, samples: int) -> JsonObject:
    path = ROOT / "scripts/phase4_prechange_baseline.py"
    if sha256_file(path) != FROZEN_HARNESS_SHA256:
        raise ValueError("local frozen harness bytes do not match archived source.harness_sha256")
    program = (
        "import json,runpy;"
        f"m=runpy.run_path({str(path)!r});"
        f"print(json.dumps(m['_benchmark_auth'](warmup={warmup},samples={samples})))"
    )
    return as_json_dict(json_loads(run_command(sys.executable, "-c", program)))


def archived_hmac(payload: JsonObject) -> JsonObject:
    for benchmark in as_json_dict_list(payload.get("benchmarks")):
        if benchmark.get("name") == "hmac_token_verify":
            return benchmark
    raise ValueError("archived HMAC benchmark is missing")


async def capture(*, seed: int, warmup: int, samples: int) -> JsonObject:
    """Capture the current bundle against the one immutable CP-4 baseline."""
    identity = validate_archived_baseline()
    archived = load_json(DEFAULT_ARCHIVED)
    archived_hmac_result = archived_hmac(archived)
    current_hmac = run_frozen_hmac(warmup=warmup, samples=samples)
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
        "python": stable_hash(archived_environment.get("python")),
        "dependencies": stable_hash(archived_environment.get("dependency_versions")),
        "environment": stable_hash({key: archived_environment.get(key) for key in environment_dimensions()}),
        "workload": stable_hash(
            {
                "name": archived_hmac_result.get("name"),
                "warmup": archived_hmac_result.get("warmup_iterations"),
                "samples": archived_hmac_result.get("sample_count"),
                "concurrency": archived_hmac_result.get("concurrency"),
                "payload_bytes": archived_hmac_result.get("payload_bytes"),
                "seed": seed,
            }
        ),
    }
    current_fingerprint: dict[str, str] = {
        "core_source": working_tree_hash(),
        "python": stable_hash(sys.version),
        "dependencies": dependency_fingerprint(),
        "environment": stable_hash(environment_dimensions()),
        "workload": stable_hash(workload),
    }
    comparison = compare_hmac(
        baseline_p95_ms=as_float(as_json_dict(archived_hmac_result.get("results")).get("p95_ms")),
        current_p95_ms=as_float(as_json_dict(current_hmac.get("results")).get("p95_ms")),
        baseline_fingerprint=baseline_fingerprint,
        current_fingerprint=current_fingerprint,
    )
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
    return {
        "schema": "contextunity.phase4-current-validation.v1",
        "captured_at": datetime.now(UTC).isoformat(),
        "seed": seed,
        "archived_baseline": identity,
        "comparison_policy": {
            "hmac": "relative only when every fingerprint dimension matches",
            "legacy_trace": "non-comparable",
            "legacy_dlq": "non-comparable",
        },
        "hmac": {
            "baseline_p95_ms": as_float(as_json_dict(archived_hmac_result.get("results")).get("p95_ms")),
            "current": current_hmac,
            "baseline_fingerprint": dict[str, JsonValue](baseline_fingerprint),
            "current_fingerprint": dict[str, JsonValue](current_fingerprint),
            "comparison": comparison,
        },
        "gate_registry": {
            "expected_ids": list[JsonValue](GATE_IDS),
            "receipts": list[JsonValue](),
            "status": "pending-owner-commands",
        },
        "current_benchmarks": current_benchmarks,
        "blockers": list[JsonValue](
            ["current canonical benchmark lanes and 25 owner-command receipts are not yet captured"]
        ),
    }
