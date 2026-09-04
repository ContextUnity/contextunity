"""Tests for Phase 3 M00 deterministic fixtures (seed 43)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import ModuleType

import pytest
from contextunity.core.narrowing import as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.types import JsonDict

from . import load_phase3_fixtures
from .generate_phase3_fixtures import SEED, build_phase3_fixture_set, check_phase3_fixture_profile

FIXTURE_DIR = Path(__file__).parent


def test_generator_is_reproducible() -> None:
    assert build_phase3_fixture_set(seed=SEED, small=True) == build_phase3_fixture_set(seed=SEED, small=True)


def test_golden_fixture_shapes_and_invariants() -> None:
    data = load_phase3_fixtures()
    conversations = as_json_dict(data["conversations"])
    for tenant, sessions_raw in conversations.items():
        sessions = as_json_dict_list(sessions_raw)
        assert len(sessions) > 0
        first = sessions[0]
        assert as_str(first["tenant_id"]) == tenant
        assert "messages" in first
        assert "graph_run_id" in first

    braincells = as_json_dict(data["braincells"])
    cell_ids: set[str] = set()
    for cells_raw in braincells.values():
        for cell in as_json_dict_list(cells_raw):
            cell_ids.add(as_str(cell["id"]))
    emb = as_json_dict_list(data["embedding_enrichment"])
    statuses = {as_str(item["embedding_status"]) for item in emb}
    assert {"pending", "ready", "failed", "skipped"} <= statuses
    assert all(as_str(item["cell_id"]) in cell_ids for item in emb)
    failed = [item for item in emb if as_str(item.get("embedding_status")) == "failed"]
    assert any(as_str(item.get("dlq_event")) == "embedding_generation_failed" for item in failed)
    assert all("payload_ref" in as_json_dict(item["metadata"]) for item in emb)

    models_yml = as_str(data["models_yml"])
    assert "mock/cheap-fast" in models_yml
    assert "capabilities" in models_yml
    assert "policy_class" in models_yml
    feds = as_json_dict_list(data["federated_bindings"])
    assert any(item.get("graph_scoped") for item in feds)
    assert any(item.get("success") is True for item in feds)
    assert any(item.get("success") is False and as_str(item.get("fault")) == "federated_fault" for item in feds)
    assert all("conversation_id" in item and "graph_run_id" in item and "tool_result" in item for item in feds)

    docs_raw = data.get("documentation_sources", {})
    if docs_raw:
        docs = as_json_dict(docs_raw)
        assert any("proto" in key.lower() or "DOC" in str(value) for key, value in docs.items())

    conversation_records = as_json_dict(data["conversation_records"])
    assert conversation_records
    for tenant_id, rows_raw in conversation_records.items():
        rows = as_json_dict_list(rows_raw)
        assert {as_str(row["age_bucket"]) for row in rows} == {"recent", "old"}
        assert all(as_str(row["tenant_id"]) == tenant_id for row in rows)

    tenants = {as_str(row["tenant_id"]): row for row in as_json_dict_list(data["tenants"])}
    assert {"acme_backend", "commerce-pim", "contextmed", "_test", "_doc"} <= tenants.keys()
    assert tenants["_doc"]["docs_authority"] is True

    faults = {as_str(row["fault"]): row for row in as_json_dict_list(data["faults"])}
    assert {
        "pii",
        "invalid_doc_metadata",
        "model_budget_exceeded",
        "brain_unavailable",
        "embedding_failed",
        "federated_fault",
        "reference_mismatch",
        "tenant_mismatch",
    } <= faults.keys()
    assert all("expected_event" in row for row in faults.values())

    manifest = as_json_dict(data["manifest"])
    counts = as_json_dict(manifest["counts"])
    files = as_json_dict(manifest["files"])
    assert as_str(manifest["profile"]) == "golden"
    assert as_int(counts["conversations_total"]) == 80
    assert as_int(counts["braincells_total"]) == 200
    assert as_int(counts["tenants"]) == 5
    assert "braincells_seed_43.json" in files

    synapses = as_json_dict(data["synapses"])
    assert as_int(synapses.get("seed", 0)) == 42 or "synapses" in synapses
    assert (FIXTURE_DIR.parent / "phase2" / "synapses_seed_42.json").exists()


def _isolated_scale_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ModuleType, Path]:
    from . import generate_phase3_fixtures as generator

    fixture_root = tmp_path / "fixtures"
    phase3_root = fixture_root / "phase3"
    phase2_root = fixture_root / "phase2"
    phase3_root.mkdir(parents=True)
    phase2_root.mkdir(parents=True)
    shutil.copy2(
        FIXTURE_DIR.parent / "phase2" / "synapses_seed_42.json",
        phase2_root / "synapses_seed_42.json",
    )
    monkeypatch.setattr(generator, "FIXTURE_DIR", phase3_root)
    monkeypatch.setattr(generator, "GENERATED_DIR", phase3_root / "generated")
    return generator, generator.write_phase3_fixture_profile("scale")


def test_scale_profile_is_generated_on_demand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _generator, path = _isolated_scale_profile(tmp_path, monkeypatch)
    assert path.name == "scale"
    assert check_phase3_fixture_profile("scale") == []
    manifest = as_json_dict(json.loads((path / "fixtures_manifest_seed_43.json").read_text()))
    counts = as_json_dict(manifest["counts"])
    assert as_str(manifest["profile"]) == "scale"
    assert as_int(counts["conversations_total"]) == 500
    assert as_int(counts["braincells_total"]) == 10_000


def test_check_detects_stale_generated_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _generator, profile_path = _isolated_scale_profile(tmp_path, monkeypatch)
    path = profile_path / "fixtures_manifest_seed_43.json"
    original = path.read_text()
    path.write_text(original.replace('"braincells_total": 10000', '"braincells_total": 9999', 1))
    assert "fixtures_manifest_seed_43.json:counts" in check_phase3_fixture_profile("scale")


def test_golden_profile_check_is_clean() -> None:
    assert check_phase3_fixture_profile("golden") == []


@pytest.mark.skipif(
    not (FIXTURE_DIR / "conversations_seed_43.json").exists(),
    reason="run generator to produce committed data",
)
def test_committed_data_matches_generator() -> None:
    loaded: JsonDict = load_phase3_fixtures()
    gen = build_phase3_fixture_set(seed=SEED, small=True)
    assert loaded["conversations"] == gen["conversations"]
    assert loaded["braincells"] == gen["braincells"]
    assert loaded["embedding_enrichment"] == gen["embedding_enrichment"]
    assert loaded["federated_bindings"] == gen["federated_bindings"]
    assert loaded["conversation_records"] == gen["conversation_records"]
    assert loaded["tenants"] == gen["tenants"]
    assert loaded["faults"] == gen["faults"]
    assert loaded["models_yml"] == gen["models_yml"]
