"""Determinism and structural-coverage tests for the Synapse fixtures."""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

from contextunity.core.narrowing import as_float, as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.types import JsonDict

_FIXTURES_DIR = Path(__file__).parent
if str(_FIXTURES_DIR) not in sys.path:
    sys.path.insert(0, str(_FIXTURES_DIR))

from generate_synapses_seed import (  # noqa: E402
    FAULT_CLASSES,
    MIN_GRAPH_RUNS_PER_TENANT,
    MIN_PER_FAULT_CLASS,
    NODE_ROLES,
    SEED,
    TENANTS,
    build_phase2_fixture_set,
    generate_synapses,
)

FIXTURE_PATH = Path(__file__).with_name("synapses_seed_42.json")


def _small(**kwargs: int) -> JsonDict:
    defaults: dict[str, int] = {
        "synapses_per_tenant": 300,
        "conversation_records_per_tenant": 50,
        "cells_per_tenant": 20,
    }
    defaults.update(kwargs)
    return build_phase2_fixture_set(**defaults)


def test_same_seed_reproduces_byte_identical_output() -> None:
    assert json.dumps(_small(), sort_keys=True) == json.dumps(_small(), sort_keys=True)


def test_different_seed_changes_output() -> None:
    seed_42 = _small(seed=42)
    seed_43 = _small(seed=43)
    assert seed_42["synapses"] != seed_43["synapses"]


def test_committed_fixture_matches_generator_and_invariants() -> None:
    committed = as_json_dict(json.loads(FIXTURE_PATH.read_text()))
    counts = as_json_dict(committed["counts"])
    regenerated = build_phase2_fixture_set(
        synapses_per_tenant=as_int(counts["synapses_per_tenant"]),
        conversation_records_per_tenant=as_int(counts["conversation_records_per_tenant"]),
        cells_per_tenant=as_int(counts["cells_per_tenant"]),
    )
    assert json.dumps(committed, sort_keys=True) == json.dumps(regenerated, sort_keys=True)
    assert as_int(committed["seed"]) == SEED == 42

    synapses = as_json_dict_list(committed["synapses"])
    synapse_tenants = {as_str(row["tenant_id"]) for row in synapses}
    assert synapse_tenants == set(TENANTS)
    assert "_doc" not in synapse_tenants

    for tenant_id in TENANTS:
        rows = [row for row in synapses if as_str(row["tenant_id"]) == tenant_id]
        run_ids = {as_str(row["graph_run_id"]) for row in rows}
        assert len(run_ids) >= MIN_GRAPH_RUNS_PER_TENANT, tenant_id
        assert {as_str(row["node_role"]) for row in rows} == set(NODE_ROLES), tenant_id

    for row in synapses:
        metadata = as_json_dict(row["metadata"])
        assert as_str(metadata["run_outcome"]) in ("success", "failure")
        fault_class = as_str(row["fault_class"]) if row["fault_class"] else ""
        q_action_f = as_float(row["q_action"])
        if fault_class == "agent_fault":
            assert q_action_f < 0.5, row["id"]
        elif fault_class:
            assert q_action_f >= 0.5, row["id"]

    fault_counts = Counter(as_str(row["fault_class"]) for row in synapses if row["fault_class"])
    for fault_class in FAULT_CLASSES:
        assert fault_counts[fault_class] >= MIN_PER_FAULT_CLASS, fault_class

    for row in synapses[:200]:
        expected = round(
            as_float(row["q_action"]) * 0.5 + as_float(row["q_hypothesis"]) * 0.3 + as_float(row["q_relevance"]) * 0.2,
            4,
        )
        assert as_float(row["q_composite"]) == expected, row["id"]

    refs = as_json_dict_list(committed["reference_fixtures"])
    cases = {as_str(ref["case"]) for ref in refs}
    assert cases == {"valid", "expired", "missing", "tenant_mismatched", "hash_mismatched"}
    by_case = {as_str(ref["case"]): ref for ref in refs}
    assert as_str(by_case["expired"]["expires_at"]) < as_str(by_case["valid"]["expires_at"])
    assert as_str(by_case["tenant_mismatched"]["origin_tenant_id"]) != "acme_backend"
    assert as_str(by_case["hash_mismatched"]["content_hash"]) != as_str(by_case["valid"]["content_hash"])

    test_rows = [row for row in synapses if as_str(row["tenant_id"]) == "_test"]
    assert test_rows
    assert all(as_json_dict(row["metadata"])["fixture"] is True for row in test_rows)
    assert {as_str(row["tenant_id"]) for row in as_json_dict_list(committed["conversation_records"])} == set(TENANTS)
    assert {as_str(row["tenant_id"]) for row in as_json_dict_list(committed["cells"])} == set(TENANTS)


def test_default_call_produces_10k_per_tenant() -> None:
    rows = generate_synapses("acme_backend", 10_000, random.Random(42))
    assert len(rows) == 10_000
    assert len({as_str(row["graph_run_id"]) for row in rows}) >= MIN_GRAPH_RUNS_PER_TENANT
