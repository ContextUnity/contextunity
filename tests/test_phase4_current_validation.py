from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "phase4_current_validation.py"
ARCHIVED = ROOT / "docs" / "audit" / "phase4-prechange-baseline.json"


def _load_script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_archived_baseline_identity_and_scope_are_fail_closed(tmp_path: Path) -> None:
    module = _load_script("phase4_validation_baseline")
    archived = json.loads(ARCHIVED.read_text(encoding="utf-8"))

    identity = module.validate_archived_baseline(ARCHIVED)

    assert identity["artifact_sha256"] == module.sha256_file(ARCHIVED)
    assert identity["harness_sha256"] == archived["source"]["harness_sha256"]
    assert identity["legacy_trace_comparison"] == "non-comparable"
    assert identity["legacy_dlq_comparison"] == "non-comparable"

    alternate = tmp_path / "baseline.json"
    alternate.write_text(json.dumps(archived, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="canonical path"):
        module.validate_archived_baseline(alternate)


def test_cli_rejects_alternate_archived_input(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_script("phase4_current_validation")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--archived", "other.json"])

    with pytest.raises(SystemExit, match="2"):
        module._parse_args()


def test_hmac_comparison_requires_every_fingerprint_dimension() -> None:
    module = _load_script("phase4_validation_fingerprints")
    baseline = {
        "core_source": "a",
        "python": "b",
        "dependencies": "c",
        "environment": "d",
        "workload": "e",
    }
    current = dict(baseline)

    comparable = module.compare_hmac(
        baseline_p95_ms=1.0,
        current_p95_ms=1.1,
        baseline_fingerprint=baseline,
        current_fingerprint=current,
    )
    assert comparable == {
        "status": "pass",
        "relative_change_percent": 10.0,
        "threshold_percent": 15.0,
        "mismatched_dimensions": [],
    }

    current["core_source"] = "changed-working-byte"
    non_comparable = module.compare_hmac(
        baseline_p95_ms=1.0,
        current_p95_ms=0.5,
        baseline_fingerprint=baseline,
        current_fingerprint=current,
    )
    assert non_comparable["status"] == "non-comparable"
    assert non_comparable["mismatched_dimensions"] == ["core_source"]
    assert "relative_change_percent" not in non_comparable


@pytest.mark.asyncio
async def test_run_recorder_benchmark_uses_bounded_local_product_path() -> None:
    module = _load_script("phase4_validation_runtime_benchmarks")

    result = await module.benchmark_run_recorder(warmup=1, samples=5)

    assert result["name"] == "router_run_recorder_typed_record"
    assert result["product_path"].endswith("RuntimeRunRecorder.on_chain_start")
    assert result["external_io"] == "none"
    assert result["sample_count"] == 5
    assert len(result["results"]["raw_samples_ms"]) == 5
    assert result["target"]["p95_ms_max"] == 2.0


@pytest.mark.asyncio
async def test_degraded_brain_reads_keep_tenants_isolated_under_50_readers() -> None:
    module = _load_script("phase4_validation_runtime_benchmarks")

    result = await module.benchmark_degraded_brain_reads(concurrency=50)

    assert result["name"] == "policy_selected_degraded_brain_reads"
    assert result["degraded_reads"] == 50
    assert result["resolved_depth"] == "shallow"
    assert result["tenant_operation_counts"] == {"cp4-a": 1, "cp4-b": 1}
    assert result["cross_tenant_leak"] is False
    assert result["results"]["p95_ms"] <= 50.0


@pytest.mark.asyncio
async def test_exact_brain_read_coalescer_uses_one_owner_for_identical_reads() -> None:
    module = _load_script("phase4_validation_runtime_benchmarks")

    result = await module.benchmark_brain_read_coalescer(concurrency=5)

    assert result["name"] == "exact_brain_read_coalescer"
    assert result["owner_executions"] == 1
    assert result["coalesced_waiters"] == 4
    assert result["cross_tenant_shared"] is False
    assert result["results"]["p95_ms"] <= 1.0


@pytest.mark.asyncio
async def test_gateway_benchmark_records_one_provider_call_and_one_telemetry_record() -> None:
    module = _load_script("phase4_validation_runtime_benchmarks")

    result = await module.benchmark_invocation_gateway(warmup=1, samples=5)

    assert result["name"] == "model_invocation_gateway_no_provider_io"
    assert result["provider_calls"] == 6
    assert result["successful_telemetry_records"] == 6
    assert result["failed_telemetry_records"] == 0
    assert result["results"]["p95_ms"] <= 1.0


@pytest.mark.asyncio
async def test_postgres_terminal_finalization_requires_live_dsn() -> None:
    module = _load_script("phase4_validation_storage_benchmarks")

    result = await module.benchmark_postgres_terminal_finalization(dsn=None, warmup=1, samples=2)

    assert result["name"] == "execution_trace_terminal_finalization_postgres"
    assert result["status"] == "required-live-dsn-unavailable"
    assert result["passed"] is False


@pytest.mark.asyncio
async def test_terminal_finalization_benchmark_uses_existing_indexed_duplicate_path() -> None:
    module = _load_script("phase4_validation_storage_benchmarks")

    result = await module.benchmark_terminal_finalization(warmup=1, samples=5, trace_rows=5)

    assert result["name"] == "execution_trace_terminal_finalization_duplicate"
    assert result["product_path"].endswith("SqliteBrainStore.finalize_execution_trace")
    assert result["seed_rows"] == 5
    assert result["duplicate_outcome"] == "duplicate"
    assert result["index"] == "idx_execution_traces_run"
    assert len(result["results"]["raw_samples_ms"]) == 5


def test_fault_spool_replay_benchmark_proves_idempotency_and_rate() -> None:
    module = _load_script("phase4_validation_fault_benchmark")

    # A ten-record run is dominated by one scheduler or filesystem pause.
    result = module.benchmark_fault_spool_replay(occurrences=100)

    assert result["name"] == "fault_spool_occurrence_replay"
    assert result["replayed_occurrences"] == 100
    assert result["duplicate_append_created_record"] is False
    assert result["results"]["throughput_occurrences_min"] >= 1_000
    assert result["target"]["throughput_occurrences_min_min"] == 1_000


def test_receipt_registry_is_exactly_once_and_rejects_unknown_gate() -> None:
    module = _load_script("phase4_validation_capture")
    registry = module.GateReceiptRegistry(("G-1", "G-2"))

    registry.record("G-1", status="pass", evidence=["pytest:a"])
    with pytest.raises(ValueError, match="exactly once"):
        registry.record("G-1", status="pass", evidence=["pytest:a"])
    with pytest.raises(ValueError, match="unknown gate"):
        registry.record("G-3", status="pass", evidence=["pytest:a"])
    with pytest.raises(ValueError, match="missing gate receipts"):
        registry.finalize()

    registry.record("G-2", status="pass", evidence=["pytest:b"])
    assert [receipt["gate_id"] for receipt in registry.finalize()] == ["G-1", "G-2"]
