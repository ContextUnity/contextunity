"""Acceptance tests for the contract-neutral Phase 4 seed-44 corpus."""

from __future__ import annotations

import copy
import hashlib
import uuid
from pathlib import Path
from typing import TypeVar

import pytest
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, JsonValue, is_json_dict

from . import (
    FIXTURE_DIR,
    FORBIDDEN_CONTENT_KEYS,
    MANIFEST_FILE,
    SCENARIOS_FILE,
    SCHEMA,
    SEED,
    load_phase4_fixtures,
    validate_phase4_fixtures,
)
from .generate_phase4_fixtures import (
    DIRECTIONS,
    VARIANTS,
    build_phase4_corpus,
    build_phase4_fixture_files,
    canonical_json_bytes,
    check_phase4_fixture_files,
    write_phase4_fixture_files,
)
from .models import (
    BrainReadPressureScenario,
    DagCoordinationScenario,
    FaultSpoolScenario,
    ModelInvocationScenario,
    Phase4Scenario,
    TerminalOutcomeScenario,
    ToolEffectScenario,
    UdbExposureScenario,
)

ScenarioT = TypeVar("ScenarioT", bound=Phase4Scenario)


def _scenario(key: str, scenario_type: type[ScenarioT]) -> ScenarioT:
    scenario = load_phase4_fixtures().by_key(key)
    assert isinstance(scenario, scenario_type)
    return scenario


def _walk(value: JsonValue) -> list[tuple[str, JsonValue]]:
    found: list[tuple[str, JsonValue]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            found.append((key, child))
            found.extend(_walk(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_walk(child))
    return found


def _manifest(files: dict[str, bytes]) -> JsonDict:
    value = json_loads(files[MANIFEST_FILE].decode())
    assert is_json_dict(value)
    return value


def _scenario_input(corpus: JsonDict, key: str) -> JsonDict:
    scenarios = corpus.get("scenarios")
    assert isinstance(scenarios, list)
    for row in scenarios:
        if not is_json_dict(row) or row.get("key") != key:
            continue
        input_value = row.get("input")
        assert is_json_dict(input_value)
        return input_value
    raise AssertionError(f"missing scenario: {key}")


def test_builder_is_pure_and_byte_deterministic(tmp_path: Path) -> None:
    before = tuple(tmp_path.iterdir())
    first = build_phase4_fixture_files()
    second = build_phase4_fixture_files()
    assert first == second
    assert tuple(tmp_path.iterdir()) == before
    assert canonical_json_bytes(build_phase4_corpus()) == first[SCENARIOS_FILE]


def test_explicit_writer_is_tmp_path_safe_and_loader_is_typed(tmp_path: Path) -> None:
    paths = write_phase4_fixture_files(tmp_path)
    assert {path.name for path in paths} == {SCENARIOS_FILE, MANIFEST_FILE}
    loaded = load_phase4_fixtures(tmp_path)
    assert loaded.schema == SCHEMA
    assert loaded.seed == SEED
    assert len(loaded.scenarios) == len(DIRECTIONS) * len(VARIANTS)
    assert loaded.by_key("model_invocation.success").tenant_id in {
        "acme_backend",
        "commerce-pim",
        "contextmed",
        "_doc",
        "_test",
    }
    assert len(loaded.for_direction("tool_effect")) == len(VARIANTS)


def test_committed_files_match_builder_and_manifest_hash() -> None:
    assert check_phase4_fixture_files() == []
    loaded = load_phase4_fixtures()
    scenario_record = loaded.manifest.files[SCENARIOS_FILE]
    content = (FIXTURE_DIR / SCENARIOS_FILE).read_bytes()
    assert scenario_record.bytes == len(content)
    assert scenario_record.sha256 == f"sha256:{hashlib.sha256(content).hexdigest()}"


def test_every_direction_has_required_owner_derivation_variants() -> None:
    loaded = load_phase4_fixtures()
    assert {row.direction for row in loaded.scenarios} == set(DIRECTIONS)
    for direction in DIRECTIONS:
        rows = loaded.for_direction(direction)
        assert {row.variant for row in rows} == set(VARIANTS)
        assert all(row.expected.owner_golden_output is None for row in rows)


def test_uuidv5_identity_order_and_canonical_serialization() -> None:
    loaded = load_phase4_fixtures()
    keys = [row.key for row in loaded.scenarios]
    assert keys == sorted(keys)
    for row in loaded.scenarios:
        expected = uuid.uuid5(uuid.NAMESPACE_URL, f"{SCHEMA}:{SEED}:{row.key}")
        assert row.scenario_id == str(expected)
        assert expected.version == 5
    parsed = json_loads((FIXTURE_DIR / SCENARIOS_FILE).read_text(encoding="utf-8"))
    assert is_json_dict(parsed)
    assert canonical_json_bytes(parsed) == (FIXTURE_DIR / SCENARIOS_FILE).read_bytes()


def test_privacy_and_tenant_boundaries_are_fail_closed() -> None:
    loaded = load_phase4_fixtures()
    for row in loaded.scenarios:
        for key, value in _walk(row.model_dump(mode="json")):
            assert key.lower() not in FORBIDDEN_CONTENT_KEYS
            if isinstance(value, str):
                assert "@example." not in value.lower()
                assert "-----begin " not in value.lower()
        if row.tenant_id == "_test":
            assert row.production_learning_export is False
        if row.tenant_id == "_system":
            assert row.internal_platform_test is True


def test_raw_llm_content_and_schema_drift_are_rejected() -> None:
    corpus = copy.deepcopy(build_phase4_corpus())
    files = build_phase4_fixture_files()
    manifest = _manifest(files)
    _scenario_input(corpus, "brain_read_pressure.cancel")["raw_prompt"] = "synthetic but forbidden"
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        validate_phase4_fixtures(corpus, manifest)

    drifted = copy.deepcopy(build_phase4_corpus())
    drifted["schema"] = "contextunity.phase4.scenarios/v2"
    with pytest.raises(ValueError, match="schema"):
        validate_phase4_fixtures(drifted, manifest)


@pytest.mark.parametrize(
    ("direction", "required_field"),
    [
        ("brain_read_pressure", "authority_key"),
        ("conversation_synthesis", "conversation_ref"),
        ("dag_coordination", "fan_out_slots"),
        ("execution_identity", "project_id"),
        ("fault_recovery", "fault_kind"),
        ("fault_spool", "spool_case"),
        ("memory_source_reference", "source_kind"),
        ("model_invocation", "invocation_shape"),
        ("terminal_outcome", "finalization_key"),
        ("tool_effect", "effect_state"),
        ("udb_exposure", "fingerprint_version"),
    ],
)
def test_each_direction_rejects_missing_required_input(
    direction: str,
    required_field: str,
) -> None:
    corpus = copy.deepcopy(build_phase4_corpus())
    manifest = _manifest(build_phase4_fixture_files())
    _scenario_input(corpus, f"{direction}.success").pop(required_field)
    with pytest.raises(ValueError, match="Field required"):
        validate_phase4_fixtures(corpus, manifest)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("unexpected_field", "Patient Oleksii at 10 Main Street has HIV"),
        ("visibility_key", "PUBLIC_EVERYONE"),
        ("deadline_ms", "soon"),
    ],
)
def test_closed_input_rejects_extra_invalid_enum_and_wrong_type(
    field: str,
    value: JsonValue,
) -> None:
    corpus = copy.deepcopy(build_phase4_corpus())
    manifest = _manifest(build_phase4_fixture_files())
    _scenario_input(corpus, "brain_read_pressure.cancel")[field] = value
    with pytest.raises(ValueError):
        validate_phase4_fixtures(corpus, manifest)


def test_specialized_inputs_cover_phase4_owner_pressure() -> None:
    loaded = load_phase4_fixtures()
    model_rows = loaded.for_direction("model_invocation")
    assert all(isinstance(row, ModelInvocationScenario) for row in model_rows)
    model_shapes = {row.input.invocation_shape for row in model_rows if isinstance(row, ModelInvocationScenario)}
    assert {
        "base_generate",
        "base_stream",
        "tool_bound_ainvoke",
        "provider_fallback",
        "background_platform",
    } <= model_shapes

    effects = loaded.for_direction("tool_effect")
    assert all(isinstance(row, ToolEffectScenario) for row in effects)
    assert {row.input.effect_state for row in effects if isinstance(row, ToolEffectScenario)} >= {
        "not_started",
        "committed",
        "unknown",
    }
    assert any(row.input.compensation_state == "compensated" for row in effects if isinstance(row, ToolEffectScenario))

    dag = _scenario("dag_coordination.success", DagCoordinationScenario).input
    assert dag.reduction_order == ["research", "policy", "action"]
    assert len(dag.fan_out_slots) == 3
    assert _scenario("dag_coordination.conflict", DagCoordinationScenario).input.conflicting_slot == "policy"
    assert any(
        slot.expires_after_ms == 0
        for slot in _scenario("dag_coordination.failure", DagCoordinationScenario).input.fan_out_slots
    )


def test_udb_brain_spool_and_terminal_reject_cases_are_explicit() -> None:
    assert _scenario("udb_exposure.success", UdbExposureScenario).input.routine_success_excluded is True
    assert _scenario("udb_exposure.conflict", UdbExposureScenario).input.candidate_relation == "stale_cas"
    assert _scenario("brain_read_pressure.conflict", BrainReadPressureScenario).input.near_miss_dimension == "authority"
    assert _scenario("fault_spool.failure", FaultSpoolScenario).input.spool_case == "malformed_poison"
    assert _scenario("fault_spool.dependency_failure", FaultSpoolScenario).input.spool_case == "crash_restart_recovery"
    assert _scenario("terminal_outcome.duplicate", TerminalOutcomeScenario).input.duplicate_digest_matches is True
    assert _scenario("terminal_outcome.failure", TerminalOutcomeScenario).input.request_replan is True


def test_loader_rejects_tampered_file_before_consumption(tmp_path: Path) -> None:
    write_phase4_fixture_files(tmp_path)
    scenario_path = tmp_path / SCENARIOS_FILE
    scenario_path.write_bytes(scenario_path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="hash/size mismatch"):
        load_phase4_fixtures(tmp_path)


def test_manifest_counts_are_canonical() -> None:
    loaded = load_phase4_fixtures()
    counts = loaded.manifest.counts
    assert counts.scenarios_total == len(DIRECTIONS) * len(VARIANTS)
    assert counts.by_direction == {direction: len(VARIANTS) for direction in DIRECTIONS}
    assert counts.by_variant == {variant: len(DIRECTIONS) for variant in VARIANTS}
