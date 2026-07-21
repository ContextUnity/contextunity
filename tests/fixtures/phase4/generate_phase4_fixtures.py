"""Pure deterministic builder and explicit writer for Phase 4 seed-44 fixtures.

The module has no import-time writes. Regenerate or verify the committed corpus:

    uv run python tests/fixtures/phase4/generate_phase4_fixtures.py --write
    uv run python tests/fixtures/phase4/generate_phase4_fixtures.py --check
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import uuid
from pathlib import Path

from contextunity.core.types import JsonDict, JsonValue

if __package__:
    from . import FIXTURE_DIR, MANIFEST_FILE, MANIFEST_SCHEMA, SCENARIOS_FILE, SCHEMA, SEED
else:
    from models import MANIFEST_SCHEMA, SCHEMA, SEED

    FIXTURE_DIR = Path(__file__).parent
    MANIFEST_FILE = "fixtures_manifest_seed_44.json"
    SCENARIOS_FILE = "scenarios_seed_44.json"

DIRECTIONS = (
    "brain_read_pressure",
    "conversation_synthesis",
    "dag_coordination",
    "execution_identity",
    "fault_recovery",
    "fault_spool",
    "memory_source_reference",
    "model_invocation",
    "terminal_outcome",
    "tool_effect",
    "udb_exposure",
)
VARIANTS = (
    "cancel",
    "conflict",
    "dependency_failure",
    "duplicate",
    "failure",
    "gate_off",
    "success",
    "tenant_security",
)
TENANTS = ("acme_backend", "commerce-pim", "contextmed", "_doc", "_test")


def _uuid(key: str, *, seed: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SCHEMA}:{seed}:{key}"))


def _hash_ref(key: str, *, seed: int) -> str:
    value = f"{SCHEMA}:{seed}:{key}".encode()
    return f"sha256:{hashlib.sha256(value).hexdigest()}"


def canonical_json_bytes(value: JsonValue) -> bytes:
    """Serialize JSON with one canonical ordering/whitespace/encoding policy."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _variant_outcome(variant: str) -> JsonDict:
    outcomes: dict[str, JsonDict] = {
        "success": {"disposition": "accepted", "terminal_status": "succeeded"},
        "gate_off": {"disposition": "not_started", "terminal_status": "disabled"},
        "failure": {"disposition": "rejected", "terminal_status": "failed"},
        "cancel": {"disposition": "accepted", "terminal_status": "cancelled"},
        "duplicate": {"disposition": "deduplicated", "terminal_status": "succeeded"},
        "conflict": {"disposition": "rejected", "terminal_status": "conflict"},
        "dependency_failure": {"disposition": "degraded", "terminal_status": "failed"},
        "tenant_security": {"disposition": "rejected", "terminal_status": "security_rejected"},
    }
    return dict(outcomes[variant])


def _base_refs(key: str, *, seed: int) -> JsonDict:
    return {
        "correlation_id": _uuid(f"{key}.correlation", seed=seed),
        "execution_id": _uuid(f"{key}.execution", seed=seed),
        "graph_run_id": _uuid(f"{key}.graph_run", seed=seed),
        "operation_id": _uuid(f"{key}.operation", seed=seed),
    }


def _direction_input(direction: str, variant: str, key: str, *, seed: int) -> JsonDict:
    refs = _base_refs(key, seed=seed)
    common: JsonDict = {
        **refs,
        "config_enabled": variant != "gate_off",
        "dependency_available": variant != "dependency_failure",
        "attempt": 2 if variant in {"duplicate", "conflict"} else 1,
    }
    if variant == "tenant_security":
        common["attempted_tenant_id"] = "untrusted-external"

    if direction == "execution_identity":
        return {
            **common,
            "project_id": "fixture-project",
            "principal_ref": _hash_ref(f"{key}.principal", seed=seed),
            "operation": "graph.execute",
            "trigger": "operator_request",
            "identity_reused_for_run": variant != "conflict",
        }
    if direction == "model_invocation":
        shapes = {
            "success": "base_generate",
            "gate_off": "base_stream",
            "failure": "tool_bound_ainvoke",
            "cancel": "base_stream",
            "duplicate": "provider_fallback",
            "conflict": "tool_bound_ainvoke",
            "dependency_failure": "background_platform",
            "tenant_security": "provider_fallback",
        }
        return {
            **common,
            "invocation_shape": shapes[variant],
            "provider": "fixture-provider",
            "model": "fixture-model-v1",
            "operation": "bounded_classification",
            "trigger": "graph_node",
            "content_ref": _hash_ref(f"{key}.model_input", seed=seed),
            "expected_usage": {
                "input_tokens": 120 + VARIANTS.index(variant),
                "output_tokens": 24 + VARIANTS.index(variant),
                "cost_microunits": 168 + VARIANTS.index(variant),
                "latency_ms": 40 + VARIANTS.index(variant) * 7,
            },
        }
    if direction == "tool_effect":
        states = {
            "success": "committed",
            "gate_off": "not_started",
            "failure": "unknown",
            "cancel": "unknown",
            "duplicate": "committed",
            "conflict": "unknown",
            "dependency_failure": "not_started",
            "tenant_security": "not_started",
        }
        return {
            **common,
            "tool_id": "fixture.inventory.lookup",
            "effect_state": states[variant],
            "replay_class": "read_only" if variant in {"success", "duplicate"} else "replay_safe",
            "idempotency_key": _uuid(f"{key}.tool_idempotency", seed=seed),
            "compensation_state": "compensated" if variant == "cancel" else "not_requested",
            "commit_state_source": "typed_receipt",
        }
    if direction == "dag_coordination":
        slots: list[JsonValue] = []
        for index, slot in enumerate(("research", "policy", "action")):
            slots.append(
                {
                    "slot": slot,
                    "contribution_ref": _uuid(f"{key}.slot.{slot}", seed=seed),
                    "payload_hash": _hash_ref(f"{key}.slot.{slot}", seed=seed),
                    "attempt": 2 if index == 1 and variant == "dependency_failure" else 1,
                    "expires_after_ms": 0 if index == 2 and variant == "failure" else 30000,
                }
            )
        return {
            **common,
            "fan_out_slots": slots,
            "reduction_order": ["research", "policy", "action"],
            "conflicting_slot": "policy" if variant == "conflict" else None,
            "expected_mid_verdict": "continue" if variant == "success" else "hold",
            "expected_final_verdict": "accept" if variant in {"success", "duplicate"} else "reject",
        }
    if direction == "fault_recovery":
        fault_kinds = (
            "pass_by_ref_expired",
            "policy_denied",
            "provider_unavailable",
            "queue_saturated",
            "synthesis_degraded",
        )
        return {
            **common,
            "fault_kind": fault_kinds[VARIANTS.index(variant) % len(fault_kinds)],
            "error_code": f"fixture.{variant}",
            "evidence_ref": _hash_ref(f"{key}.fault", seed=seed),
            "recovery": "retry_same_identity" if variant == "dependency_failure" else "bounded_fallback",
            "redaction_policy_version": "fixture-redaction/v1",
        }
    if direction == "udb_exposure":
        return {
            **common,
            "fingerprint_version": "fixture-fingerprint/v1",
            "evidence_policy": "ErrorEvidencePolicy/v1",
            "comparison_keys": ["error_code", "operation", "provider_class"],
            "producer_idempotency_key": _uuid(f"{key}.producer", seed=seed),
            "case_revision": 2 if variant in {"duplicate", "conflict"} else 1,
            "known_F": 0.75 if variant == "failure" else 0.25,
            "known_S": 0.9 if variant == "success" else 0.4,
            "routine_success_excluded": variant == "success",
            "candidate_relation": (
                "unrelated_success" if variant == "success" else "stale_cas" if variant == "conflict" else "comparable"
            ),
        }
    if direction == "brain_read_pressure":
        return {
            **common,
            "authority_key": "tenant-memory-reader/v1",
            "visibility_key": "tenant",
            "query_hash": _hash_ref(f"{key}.query", seed=seed),
            "consistency_version": "fixture-read/v1",
            "duplicate_of": _uuid(f"{direction}.success.read", seed=seed) if variant == "duplicate" else None,
            "near_miss_dimension": "authority" if variant == "conflict" else None,
            "bulkhead_pressure": 100 if variant == "dependency_failure" else 2,
            "deadline_ms": 0 if variant == "failure" else 250,
            "cancel_requested": variant == "cancel",
        }
    if direction == "conversation_synthesis":
        return {
            **common,
            "conversation_ref": _uuid(f"{key}.conversation", seed=seed),
            "source_hash": _hash_ref(f"{key}.conversation_source", seed=seed),
            "synthesis_idempotency_key": _uuid(f"{key}.synthesis", seed=seed),
            "memory_output_ref": _hash_ref(f"{key}.memory_output", seed=seed),
            "history_available": variant != "dependency_failure",
            "phase_local_test_evidence": True,
        }
    if direction == "terminal_outcome":
        return {
            **common,
            "finalization_key": _uuid(f"{key}.finalization", seed=seed),
            "terminal_request_digest": _hash_ref(f"{key}.terminal", seed=seed),
            "duplicate_digest_matches": variant == "duplicate",
            "request_replan": variant == "failure",
            "outcome_observation": {
                "source_authority": "fixture-owner/v1",
                "observation_id": _uuid(f"{key}.observation", seed=seed),
                "delayed": variant in {"duplicate", "dependency_failure"},
            },
        }
    if direction == "fault_spool":
        cases = {
            "success": "valid_replay",
            "gate_off": "writer_disabled",
            "failure": "malformed_poison",
            "cancel": "abandoned_claim",
            "duplicate": "duplicate_replay",
            "conflict": "writer_conflict",
            "dependency_failure": "crash_restart_recovery",
            "tenant_security": "tenant_hash_mismatch",
        }
        return {
            **common,
            "spool_case": cases[variant],
            "record_hash": _hash_ref(f"{key}.spool", seed=seed),
            "writer_id": _uuid(f"{key}.writer", seed=seed),
            "storage_mode": "sqlite_wal",
            "legacy_jsonl_import": variant == "success",
        }
    if direction == "memory_source_reference":
        return {
            **common,
            "source_kind": "brain_synapse" if variant in {"success", "duplicate"} else "brain_cell",
            "source_contract_version": "phase3",
            "source_ref": _uuid(f"{key}.memory_source", seed=seed),
            "source_hash": _hash_ref(f"{key}.memory_source", seed=seed),
            "expected_verdict": "accept" if variant in {"success", "duplicate"} else "reject",
            "known_q_value_milli": 780 if variant == "success" else 310,
            "documentation_authority": variant == "gate_off",
        }
    raise ValueError(f"unknown Phase 4 fixture direction: {direction}")


def _scenario(direction: str, variant: str, *, seed: int, index: int) -> JsonDict:
    key = f"{direction}.{variant}"
    tenant_id = TENANTS[(index + VARIANTS.index(variant)) % len(TENANTS)]
    internal_platform_test = direction == "execution_identity" and variant == "tenant_security"
    if internal_platform_test:
        tenant_id = "_system"
    row: JsonDict = {
        "direction": direction,
        "expected": {
            **_variant_outcome(variant),
            "owner_golden_output": None,
            "privacy_safe": True,
        },
        "input": _direction_input(direction, variant, key, seed=seed),
        "key": key,
        "scenario_id": _uuid(key, seed=seed),
        "tenant_id": tenant_id,
        "variant": variant,
    }
    if tenant_id == "_test":
        row["production_learning_export"] = False
    if internal_platform_test:
        row["internal_platform_test"] = True
    return row


def build_phase4_corpus(seed: int = SEED) -> JsonDict:
    """Build the owner-neutral corpus in memory without filesystem or env access."""
    rows = [
        _scenario(direction, variant, seed=seed, index=direction_index)
        for direction_index, direction in enumerate(DIRECTIONS)
        for variant in VARIANTS
    ]
    rows.sort(key=lambda row: str(row["key"]))
    return {"schema": SCHEMA, "seed": seed, "scenarios": rows}


def _counts(corpus: JsonDict) -> JsonDict:
    rows = corpus["scenarios"]
    if not isinstance(rows, list):
        raise ValueError("generated Phase 4 scenarios must be a list")
    counts: JsonDict = {"scenarios_total": len(rows)}
    for dimension in ("direction", "variant", "tenant"):
        field = "tenant_id" if dimension == "tenant" else dimension
        values: JsonDict = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get(field), str):
                raise ValueError(f"generated Phase 4 scenario has invalid {field}")
            label = row[field]
            current = values.get(label, 0)
            if isinstance(current, bool) or not isinstance(current, int):
                raise ValueError(f"generated Phase 4 count is invalid for {field}.{label}")
            values[label] = current + 1
        counts[f"by_{dimension}"] = values
    return counts


def build_phase4_fixture_files(seed: int = SEED) -> dict[str, bytes]:
    """Build canonical corpus and manifest bytes without writing either file."""
    corpus = build_phase4_corpus(seed)
    scenario_bytes = canonical_json_bytes(corpus)
    scenario_digest = f"sha256:{hashlib.sha256(scenario_bytes).hexdigest()}"
    manifest: JsonDict = {
        "corpus_schema": SCHEMA,
        "counts": _counts(corpus),
        "files": {
            SCENARIOS_FILE: {
                "bytes": len(scenario_bytes),
                "sha256": scenario_digest,
            }
        },
        "generated_by": "tests.fixtures.phase4.generate_phase4_fixtures",
        "schema": MANIFEST_SCHEMA,
        "seed": seed,
    }
    return {
        SCENARIOS_FILE: scenario_bytes,
        MANIFEST_FILE: canonical_json_bytes(manifest),
    }


def write_phase4_fixture_files(output_dir: Path) -> tuple[Path, ...]:
    """Explicitly write the canonical corpus using atomic per-file replacement."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, content in build_phase4_fixture_files().items():
        destination = output_dir / name
        with tempfile.NamedTemporaryFile(dir=output_dir, delete=False) as handle:
            handle.write(content)
            temporary = Path(handle.name)
        temporary.replace(destination)
        written.append(destination)
    return tuple(written)


def check_phase4_fixture_files(root: Path = FIXTURE_DIR) -> list[str]:
    """Return names of missing or byte-stale committed fixture files."""
    expected = build_phase4_fixture_files()
    return [
        name
        for name, content in expected.items()
        if not (root / name).exists() or (root / name).read_bytes() != content
    ]


if __name__ == "__main__":
    from generator_cli import main

    raise SystemExit(main())
