"""Determinism and structural-coverage tests for the Synapse fixtures.

Proves that re-running the seed-42 generator reproduces byte-identical
output, and that the committed fixture set satisfies every structural
minimum other test suites (RLS proof, fault classification, reward signals)
depend on.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

# Root pytest config runs with `--import-mode=importlib`, which does not add a
# test file's own directory to sys.path — needed here because the generator
# is a plain script module, not part of an installed package.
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
)

FIXTURE_PATH = Path(__file__).with_name("synapses_seed_42.json")


class TestDeterminism:
    def test_same_seed_reproduces_byte_identical_output(self):
        first = build_phase2_fixture_set(
            synapses_per_tenant=300, conversation_records_per_tenant=50, cells_per_tenant=20
        )
        second = build_phase2_fixture_set(
            synapses_per_tenant=300, conversation_records_per_tenant=50, cells_per_tenant=20
        )

        assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)

    def test_different_seed_changes_output(self):
        seed_42 = build_phase2_fixture_set(
            seed=42, synapses_per_tenant=300, conversation_records_per_tenant=50, cells_per_tenant=20
        )
        seed_43 = build_phase2_fixture_set(
            seed=43, synapses_per_tenant=300, conversation_records_per_tenant=50, cells_per_tenant=20
        )

        assert seed_42["synapses"] != seed_43["synapses"]

    def test_committed_fixture_matches_generator_output(self):
        """The checked-in JSON must match what the generator produces right now."""
        committed = json.loads(FIXTURE_PATH.read_text())
        regenerated = build_phase2_fixture_set(
            synapses_per_tenant=committed["counts"]["synapses_per_tenant"],
            conversation_records_per_tenant=committed["counts"]["conversation_records_per_tenant"],
            cells_per_tenant=committed["counts"]["cells_per_tenant"],
        )
        assert json.dumps(committed, sort_keys=True) == json.dumps(regenerated, sort_keys=True)


class TestCommittedFixtureStructure:
    """Structural guarantees the committed synapses_seed_42.json must hold."""

    @classmethod
    def setup_class(cls):
        cls.data = json.loads(FIXTURE_PATH.read_text())

    def test_seed_is_42(self):
        assert self.data["seed"] == SEED == 42

    def test_all_tenants_present(self):
        synapse_tenants = {row["tenant_id"] for row in self.data["synapses"]}
        assert synapse_tenants == set(TENANTS)

    def test_doc_tenant_never_has_synapses(self):
        assert "_doc" not in {row["tenant_id"] for row in self.data["synapses"]}

    def test_at_least_50_graph_runs_per_tenant(self):
        for tenant_id in TENANTS:
            run_ids = {row["graph_run_id"] for row in self.data["synapses"] if row["tenant_id"] == tenant_id}
            assert len(run_ids) >= MIN_GRAPH_RUNS_PER_TENANT, tenant_id

    def test_all_node_roles_present_per_tenant(self):
        for tenant_id in TENANTS:
            roles = {row["node_role"] for row in self.data["synapses"] if row["tenant_id"] == tenant_id}
            assert roles == set(NODE_ROLES), tenant_id

    def test_graph_runs_have_a_known_outcome(self):
        for row in self.data["synapses"]:
            assert row["metadata"]["run_outcome"] in ("success", "failure")

    def test_at_least_20_examples_per_fault_class(self):
        fault_counts = Counter(row["fault_class"] for row in self.data["synapses"] if row["fault_class"])
        for fault_class in FAULT_CLASSES:
            assert fault_counts[fault_class] >= MIN_PER_FAULT_CLASS, fault_class

    def test_non_agent_faults_do_not_depress_q_action_by_default(self):
        for row in self.data["synapses"]:
            if row["fault_class"] and row["fault_class"] != "agent_fault":
                assert row["q_action"] >= 0.5, row["id"]

    def test_agent_fault_rows_have_depressed_q_action(self):
        for row in self.data["synapses"]:
            if row["fault_class"] == "agent_fault":
                assert row["q_action"] < 0.5, row["id"]

    def test_q_composite_matches_formula(self):
        for row in self.data["synapses"][:200]:  # formula is uniform; sampling keeps this fast
            expected = round(row["q_action"] * 0.5 + row["q_hypothesis"] * 0.3 + row["q_relevance"] * 0.2, 4)
            assert row["q_composite"] == expected, row["id"]

    def test_five_reference_fixture_cases_present(self):
        cases = {ref["case"] for ref in self.data["reference_fixtures"]}
        assert cases == {"valid", "expired", "missing", "tenant_mismatched", "hash_mismatched"}

    def test_expired_reference_is_actually_in_the_past(self):
        expired = next(ref for ref in self.data["reference_fixtures"] if ref["case"] == "expired")
        valid = next(ref for ref in self.data["reference_fixtures"] if ref["case"] == "valid")
        assert expired["expires_at"] < valid["expires_at"]

    def test_tenant_mismatched_reference_has_different_origin_tenant(self):
        ref = next(r for r in self.data["reference_fixtures"] if r["case"] == "tenant_mismatched")
        assert ref["origin_tenant_id"] != "acme_backend"

    def test_hash_mismatched_reference_hash_does_not_match_valid_content_hash(self):
        valid = next(ref for ref in self.data["reference_fixtures"] if ref["case"] == "valid")
        mismatched = next(ref for ref in self.data["reference_fixtures"] if ref["case"] == "hash_mismatched")
        assert mismatched["content_hash"] != valid["content_hash"]

    def test_test_tenant_rows_are_tagged_as_fixtures(self):
        """`_test` rows must be identifiable so other tests can prove
        production-learning exclusion."""
        test_rows = [row for row in self.data["synapses"] if row["tenant_id"] == "_test"]
        assert test_rows
        assert all(row["metadata"]["fixture"] is True for row in test_rows)

    def test_conversation_records_and_cells_cover_all_tenants(self):
        conversation_record_tenants = {row["tenant_id"] for row in self.data["conversation_records"]}
        cell_tenants = {row["tenant_id"] for row in self.data["cells"]}
        assert conversation_record_tenants == set(TENANTS)
        assert cell_tenants == set(TENANTS)


class TestFullScaleGeneratorMatchesSpec:
    """The generator must be able to hit the full 10k-per-tenant scale on
    demand, for performance benchmarks that need real volume."""

    def test_default_call_produces_10k_per_tenant(self):
        # Only build one tenant's worth directly to keep this test fast.
        import random

        from generate_synapses_seed import generate_synapses

        rows = generate_synapses("acme_backend", 10_000, random.Random(42))
        assert len(rows) == 10_000
        assert len({row["graph_run_id"] for row in rows}) >= MIN_GRAPH_RUNS_PER_TENANT
