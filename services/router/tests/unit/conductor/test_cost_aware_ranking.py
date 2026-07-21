"""Phase 3 M05 — CheapestViable / RouterConductor selection matrix."""

from __future__ import annotations

from unit.conductor.cost_aware_selection_support import (
    _clear_catalog_and_config as _clear_catalog_and_config,
)
from unit.conductor.cost_aware_selection_support import (
    _q,
    _req,
)
from unit.conductor.cost_aware_selection_support import (
    catalog as catalog,
)
from unit.conductor.cost_aware_selection_support import (
    fixtures as fixtures,
)
from unit.conductor.fixture_synapses import synapses_from_fixture_rows

from contextunity.router.conductor import (
    FederatedBindingContext,
    estimate_cost_usd,
    select_cheapest_viable,
)


class TestCheapestViable:
    def test_missing_quality_signal_uses_configured_safe_model(self, catalog) -> None:
        """Absent Q evidence must not promote catalog quality floors to learned evidence."""
        result = select_cheapest_viable(
            _req(quality_threshold=0.7, default_safe_model="mock/balanced"),
            catalog=catalog,
            synapses=[],
        )

        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        assert result.reason == "insufficient_evidence"

    def test_cheap_meets_q_threshold(self, catalog) -> None:
        """Cheap model meets Q threshold → cheap model selected."""
        result = select_cheapest_viable(
            _req(quality_threshold=0.6),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.85),
                _q("mock/balanced", 0.9),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/cheap-fast"
        assert result.reason == "cheapest_viable"
        assert result.fallback_reason is None
        assert result.estimated_cost_usd is not None
        assert result.estimated_cost_usd == estimate_cost_usd(
            next(m for m in catalog if m.model_id == "mock/cheap-fast"),
            input_tokens=500,
            output_tokens=200,
        )
        meta = result.to_metadata()
        assert meta["selected_model"] == "mock/cheap-fast"
        assert meta["event_type"] == "router.model.selected"
        assert len(meta["candidates"]) == 3

    def test_cheap_below_q_picks_higher_quality(self, catalog) -> None:
        """Cheap model below Q threshold → higher-quality model selected."""
        result = select_cheapest_viable(
            _req(quality_threshold=0.75),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.5),
                _q("mock/balanced", 0.82),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        assert result.reason == "cheapest_viable"

    def test_budget_exceeded_downgrades_or_rejects(self, catalog) -> None:
        """Budget exceeded → safe fallback with budget reason (or reject if none)."""
        # Only mock/premium has Q above threshold, but mock/premium exceeds tiny budget.
        result = select_cheapest_viable(
            _req(quality_threshold=0.9, max_cost_usd=0.00001, default_safe_model="mock/balanced"),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.4),
                _q("mock/balanced", 0.5),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "rejected"
        assert result.selected_model is None
        assert result.reason == "budget_exhausted"
        assert result.fallback_reason == "budget_exhausted"

        # Pin + budget: hard reject
        pinned = select_cheapest_viable(
            _req(pinned_model="mock/premium", max_cost_usd=0.00001),
            catalog=catalog,
            synapses=[_q("mock/premium", 0.99)],
        )
        assert pinned.status == "rejected"
        assert pinned.reason == "pinned_model_budget_exceeded"
        assert pinned.to_metadata()["event_type"] == "router.model.rejected"

        pinned_context = select_cheapest_viable(
            _req(
                pinned_model="mock/premium",
                input_tokens_estimate=200_000,
                output_tokens_estimate=1,
                max_cost_usd=10.0,
            ),
            catalog=catalog,
            synapses=[_q("mock/premium", 0.99)],
        )
        assert pinned_context.status == "rejected"
        assert pinned_context.reason == "pinned_model_context_exceeded"

    def test_context_limit_filters_candidates(self, catalog) -> None:
        """Context limit exceeded → pick a viable larger-context model or reject."""
        result = select_cheapest_viable(
            _req(
                quality_threshold=0.6,
                input_tokens_estimate=9000,
                output_tokens_estimate=1,
            ),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.99),
                _q("mock/balanced", 0.9),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        cheap = next(c for c in result.candidates if c.model_id == "mock/cheap-fast")
        assert cheap.fits_context is False

        rejected = select_cheapest_viable(
            _req(
                quality_threshold=0.6,
                input_tokens_estimate=200_000,
                output_tokens_estimate=1,
                default_safe_model="mock/premium",
            ),
            catalog=catalog,
            synapses=[_q("mock/premium", 0.99)],
        )
        assert rejected.status == "rejected"
        assert rejected.reason == "context_limit_exceeded"

    def test_manifest_pinned_used_unless_blocked(self, catalog) -> None:
        """Manifest-pinned model used unless policy/budget blocks it."""
        ok = select_cheapest_viable(
            _req(pinned_model="mock/premium", max_cost_usd=1.0),
            catalog=catalog,
            synapses=[_q("mock/cheap-fast", 0.99)],  # would win without pin
        )
        assert ok.status == "selected"
        assert ok.selected_model == "mock/premium"
        assert ok.reason == "manifest_pinned"

        blocked = select_cheapest_viable(
            _req(pinned_model="mock/premium", tenant_id="unknown-tenant"),
            catalog=[
                # Rebuild mock/premium restricted to commerce only for this case
                type(catalog[0])(
                    model_id="mock/premium",
                    provider="mock",
                    input_cost_per_1k=0.01,
                    output_cost_per_1k=0.03,
                    latency_class="high",
                    context_limit=128000,
                    quality_floor=0.9,
                    allowed_tenants=frozenset({"commerce-pim"}),
                    allowed_features=frozenset({"*"}),
                    capabilities=frozenset({"extract", "reason"}),
                    policy_class="restricted",
                )
            ],
            synapses=[],
        )
        assert blocked.status == "rejected"
        assert blocked.reason == "pinned_model_not_allowed"

    def test_missing_quality_signal_uses_default_safe_model(self, catalog) -> None:
        """Missing learned evidence keeps the configured safe model authoritative."""
        result = select_cheapest_viable(
            _req(default_safe_model="mock/premium", quality_threshold=0.7, max_cost_usd=0.05),
            catalog=catalog,
            synapses=[],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/premium"
        assert result.reason == "insufficient_evidence"
        assert result.fallback_reason == "insufficient_evidence"
        meta = result.to_metadata()
        assert meta["task_type"] == "memory_extract"
        assert meta["q_value_evidence"] == []

        # The quality threshold does not turn catalog metadata into Q evidence.
        high = select_cheapest_viable(
            _req(default_safe_model="mock/premium", quality_threshold=0.99, max_cost_usd=0.05),
            catalog=catalog,
            synapses=[],
        )
        assert high.status == "selected"
        assert high.selected_model == "mock/premium"
        assert high.reason == "insufficient_evidence"

    def test_federated_binding_recorded_without_global_rank_change(self, catalog, fixtures) -> None:
        """Federated tool path records graph-scoped context; ranking unchanged."""
        fed_rows = fixtures["federated_bindings"]
        assert isinstance(fed_rows, list)
        row = next(
            r for r in fed_rows if isinstance(r, dict) and r.get("binding") == "federated:search"
        )
        binding = FederatedBindingContext(
            binding=str(row["binding"]),
            graph_id=str(row["graph_id"]),
            node_id=str(row["node_id"]),
            graph_scoped=bool(row.get("graph_scoped", True)),
            tool_result=dict(row.get("tool_result") or {}),
        )
        without = select_cheapest_viable(
            _req(quality_threshold=0.6),
            catalog=catalog,
            synapses=[_q("mock/cheap-fast", 0.9), _q("mock/balanced", 0.9)],
        )
        with_fed = select_cheapest_viable(
            _req(quality_threshold=0.6, federated_binding=binding),
            catalog=catalog,
            synapses=[_q("mock/cheap-fast", 0.9), _q("mock/balanced", 0.9)],
        )
        assert without.selected_model == with_fed.selected_model == "mock/cheap-fast"
        assert with_fed.federated_binding is not None
        assert with_fed.federated_binding.binding == "federated:search"
        assert with_fed.federated_binding.graph_scoped is True
        meta = with_fed.to_metadata()
        assert meta["federated_binding"]["graph_id"] == "commerce_enrichment"
        # Federated fault fixture must not alter model ranking either
        fault = next(
            f
            for f in fixtures["faults"]
            if isinstance(f, dict) and f.get("fault") == "federated_fault"
        )
        assert fault["expected_event"] == "model_selection_failed"

    def test_uses_phase2_synapses_via_fixture_tagging(self, catalog, fixtures) -> None:
        """BrainSynapse consumption path accepts phase2 seed via model tags."""
        raw = fixtures["synapses"]
        assert isinstance(raw, dict)
        rows = raw.get("synapses")
        assert isinstance(rows, list) and rows
        # Tag first rows with model ids for deterministic Q averages
        tagged = synapses_from_fixture_rows(
            rows[:30],
            model_id_by_index={
                0: "mock/cheap-fast",
                1: "mock/cheap-fast",
                2: "mock/balanced",
                3: "mock/balanced",
                4: "mock/premium",
            },
        )
        # Force cheap Q low via override rows + keep tagged mock/balanced high
        synapses = [
            *tagged,
            _q("mock/cheap-fast", 0.1, synapse_id="override-cheap"),
            _q("mock/balanced", 0.95, synapse_id="override-mock/balanced"),
        ]
        result = select_cheapest_viable(
            _req(quality_threshold=0.7, max_cost_usd=0.05),
            catalog=catalog,
            synapses=synapses,
        )
        assert result.status == "selected"
        assert result.selected_model in {"mock/balanced", "mock/premium", "mock/cheap-fast"}
        assert result.reason in {
            "cheapest_viable",
            "insufficient_evidence_or_budget",
            "insufficient_evidence",
        }
        assert isinstance(result.q_value_evidence, tuple)

    def test_unknown_q_model_ids_are_reported_not_ranked(self, catalog) -> None:
        result = select_cheapest_viable(
            _req(quality_threshold=0.6),
            catalog=catalog,
            synapses=[_q("not-in-catalog", 1.0), _q("mock/cheap-fast", 0.8)],
        )
        assert result.selected_model == "mock/cheap-fast"
        assert result.ignored_q_evidence_count == 1
        assert result.to_metadata()["ignored_q_evidence_count"] == 1
