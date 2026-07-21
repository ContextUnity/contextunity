"""Tests for Phase 3 M00 deterministic fixtures (seed 43).

Verifies generator reproducibility, data shapes, and loader.
"""

from pathlib import Path

import pytest

from . import load_phase3_fixtures
from .generate_phase3_fixtures import SEED, build_phase3_fixture_set, check_phase3_fixture_profile

FIXTURE_DIR = Path(__file__).parent


def test_generator_is_reproducible():
    a = build_phase3_fixture_set(seed=SEED, small=True)
    b = build_phase3_fixture_set(seed=SEED, small=True)
    assert a == b


def test_conversations_have_expected_shape():
    data = load_phase3_fixtures()
    for tenant, sessions in data["conversations"].items():
        assert len(sessions) > 0
        s0 = sessions[0]
        assert s0["tenant_id"] == tenant
        assert "messages" in s0
        assert "graph_run_id" in s0


def test_braincells_and_embedding_states():
    data = load_phase3_fixtures()
    cell_ids = {cell["id"] for cells in data["braincells"].values() for cell in cells}
    emb = data["embedding_enrichment"]
    statuses = {item["embedding_status"] for item in emb}
    assert {"pending", "ready", "failed", "skipped"} <= statuses
    assert all(item["cell_id"] in cell_ids for item in emb)
    failed = [e for e in emb if e.get("embedding_status") == "failed"]
    assert any(f.get("dlq_event") == "embedding_generation_failed" for f in failed)
    assert all("payload_ref" in item["metadata"] for item in emb)


def test_federated_and_models():
    data = load_phase3_fixtures()
    assert "mock/cheap-fast" in data["models_yml"]
    assert "capabilities" in data["models_yml"]
    assert "policy_class" in data["models_yml"]
    feds = data["federated_bindings"]
    assert any(f.get("graph_scoped") for f in feds)
    assert any(f.get("success") is True for f in feds)
    assert any(f.get("success") is False and f.get("fault") == "federated_fault" for f in feds)
    assert all("conversation_id" in f and "graph_run_id" in f and "tool_result" in f for f in feds)


def test_documentation_sources():
    data = load_phase3_fixtures()
    docs = data.get("documentation_sources", {})
    if docs:
        assert any("proto" in k.lower() or "DOC" in str(v) for k, v in docs.items())


def test_conversation_records_tenants_and_faults():
    data = load_phase3_fixtures()
    conversation_records = data["conversation_records"]
    assert conversation_records
    for tenant_id, rows in conversation_records.items():
        assert {row["age_bucket"] for row in rows} == {"recent", "old"}
        assert all(row["tenant_id"] == tenant_id for row in rows)

    tenants = {row["tenant_id"]: row for row in data["tenants"]}
    assert {"acme_backend", "commerce-pim", "contextmed", "_test", "_doc"} <= tenants.keys()
    assert tenants["_doc"]["docs_authority"] is True

    faults = {row["fault"]: row for row in data["faults"]}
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


def test_fixture_manifest_records_golden_counts():
    data = load_phase3_fixtures()
    manifest = data["manifest"]
    assert manifest["profile"] == "golden"
    assert manifest["counts"]["conversations_total"] == 80
    assert manifest["counts"]["braincells_total"] == 200
    assert manifest["counts"]["tenants"] == 5
    assert "braincells_seed_43.json" in manifest["files"]


def _isolated_scale_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil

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
    generator, path = _isolated_scale_profile(tmp_path, monkeypatch)
    assert path.name == "scale"
    assert generator.check_phase3_fixture_profile("scale") == []
    manifest = generator._load_manifest(path / "fixtures_manifest_seed_43.json")
    assert manifest["profile"] == "scale"
    assert manifest["counts"]["conversations_total"] == 500
    assert manifest["counts"]["braincells_total"] == 10_000


def test_check_detects_stale_generated_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    generator, profile_path = _isolated_scale_profile(tmp_path, monkeypatch)
    path = profile_path / "fixtures_manifest_seed_43.json"
    original = path.read_text()
    path.write_text(original.replace('"braincells_total": 10000', '"braincells_total": 9999', 1))
    assert "fixtures_manifest_seed_43.json:counts" in generator.check_phase3_fixture_profile("scale")


def test_synapses_reused_from_phase2():
    """Phase 3 M00 must load Phase 2 synapses seed (required dependency)."""
    data = load_phase3_fixtures()
    synapses = data["synapses"]
    assert isinstance(synapses, dict)
    assert synapses.get("seed") == 42 or "synapses" in synapses or len(synapses) > 0
    phase2_path = FIXTURE_DIR.parent / "phase2" / "synapses_seed_42.json"
    assert phase2_path.exists(), "Phase 2 synapses_seed_42.json is required for Phase 3 M00"


def test_golden_profile_check_is_clean():
    """CI gate: equivalent to ``generate_phase3_fixtures.py --profile=golden --check``."""
    assert check_phase3_fixture_profile("golden") == []


@pytest.mark.skipif(
    not (FIXTURE_DIR / "conversations_seed_43.json").exists(), reason="run generator to produce committed data"
)
def test_committed_data_matches_generator():
    loaded = load_phase3_fixtures()
    gen = build_phase3_fixture_set(seed=SEED, small=True)
    assert loaded["conversations"] == gen["conversations"]
    assert loaded["braincells"] == gen["braincells"]
    assert loaded["embedding_enrichment"] == gen["embedding_enrichment"]
    assert loaded["federated_bindings"] == gen["federated_bindings"]
    assert loaded["conversation_records"] == gen["conversation_records"]
    assert loaded["tenants"] == gen["tenants"]
    assert loaded["faults"] == gen["faults"]
    assert loaded["models_yml"] == gen["models_yml"]
