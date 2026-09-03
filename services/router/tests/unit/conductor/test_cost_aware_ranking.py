"""Phase 3 M05 — CheapestViable / RouterConductor selection matrix."""

from __future__ import annotations

import pytest

from contextunity.router.conductor import (
    FederatedBindingContext,
    ModelCandidateScore,
    ModelCatalogEntry,
    estimate_cost_usd,
    select_cheapest_viable,
)

from .cost_aware_selection_support import q_evidence, selection_request

pytest_plugins = ("tests.unit.conductor.cost_aware_selection_support",)


class TestCheapestViable:
    def test_cheap_meets_q_threshold(self, catalog: list[ModelCatalogEntry]) -> None:
        """Cheap model meets Q threshold → cheap model selected."""
        result = select_cheapest_viable(
            selection_request(quality_threshold=0.6),
            catalog=catalog,
            synapses=[
                q_evidence("mock/cheap-fast", 0.85),
                q_evidence("mock/balanced", 0.9),
                q_evidence("mock/premium", 0.95),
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
        candidates = meta["candidates"]
        assert isinstance(candidates, list)
        assert len(candidates) == 3

    def test_cheap_below_q_picks_higher_quality(self, catalog: list[ModelCatalogEntry]) -> None:
        """Learned Q changes ranking from the configured safe model to a viable model."""
        request = selection_request(
            quality_threshold=0.75,
            default_safe_model="mock/cheap-fast",
        )
        evidence = [
            q_evidence("mock/cheap-fast", 0.5),
            q_evidence("mock/balanced", 0.82),
            q_evidence("mock/premium", 0.95),
        ]
        result = select_cheapest_viable(
            request,
            catalog=catalog,
            synapses=evidence,
        )
        without_evidence = select_cheapest_viable(
            request,
            catalog=catalog,
            synapses=[],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        assert result.reason == "cheapest_viable"
        balanced: ModelCandidateScore = next(
            candidate for candidate in result.candidates if candidate.model_id == "mock/balanced"
        )
        assert balanced.predicted_quality == 0.82
        assert balanced.has_q_evidence is True
        assert without_evidence.selected_model == "mock/cheap-fast"
        assert without_evidence.reason == "insufficient_evidence"

    def test_budget_exceeded_downgrades_or_rejects(self, catalog: list[ModelCatalogEntry]) -> None:
        """Budget exceeded → safe fallback with budget reason (or reject if none)."""
        # Only mock/premium has Q above threshold, but mock/premium exceeds tiny budget.
        result = select_cheapest_viable(
            selection_request(
                quality_threshold=0.9,
                max_cost_usd=0.00001,
                default_safe_model="mock/balanced",
            ),
            catalog=catalog,
            synapses=[
                q_evidence("mock/cheap-fast", 0.4),
                q_evidence("mock/balanced", 0.5),
                q_evidence("mock/premium", 0.95),
            ],
        )
        assert result.status == "rejected"
        assert result.selected_model is None
        assert result.reason == "budget_exhausted"
        assert result.fallback_reason == "budget_exhausted"

        # Pin + budget: hard reject
        pinned = select_cheapest_viable(
            selection_request(pinned_model="mock/premium", max_cost_usd=0.00001),
            catalog=catalog,
            synapses=[q_evidence("mock/premium", 0.99)],
        )
        assert pinned.status == "rejected"
        assert pinned.reason == "pinned_model_budget_exceeded"
        assert pinned.to_metadata()["event_type"] == "router.model.rejected"

        pinned_context = select_cheapest_viable(
            selection_request(
                pinned_model="mock/premium",
                input_tokens_estimate=200_000,
                output_tokens_estimate=1,
                max_cost_usd=10.0,
            ),
            catalog=catalog,
            synapses=[q_evidence("mock/premium", 0.99)],
        )
        assert pinned_context.status == "rejected"
        assert pinned_context.reason == "pinned_model_context_exceeded"

    def test_context_limit_filters_candidates(self, catalog: list[ModelCatalogEntry]) -> None:
        """Context limit exceeded → pick a viable larger-context model or reject."""
        result = select_cheapest_viable(
            selection_request(
                quality_threshold=0.6,
                input_tokens_estimate=9000,
                output_tokens_estimate=1,
            ),
            catalog=catalog,
            synapses=[
                q_evidence("mock/cheap-fast", 0.99),
                q_evidence("mock/balanced", 0.9),
                q_evidence("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        cheap: ModelCandidateScore = next(
            c for c in result.candidates if c.model_id == "mock/cheap-fast"
        )
        assert cheap.fits_context is False

        rejected = select_cheapest_viable(
            selection_request(
                quality_threshold=0.6,
                input_tokens_estimate=200_000,
                output_tokens_estimate=1,
                default_safe_model="mock/premium",
            ),
            catalog=catalog,
            synapses=[q_evidence("mock/premium", 0.99)],
        )
        assert rejected.status == "rejected"
        assert rejected.reason == "context_limit_exceeded"

    def test_manifest_pinned_used_unless_blocked(self, catalog: list[ModelCatalogEntry]) -> None:
        """Manifest-pinned model used unless policy/budget blocks it."""
        ok = select_cheapest_viable(
            selection_request(pinned_model="mock/premium", max_cost_usd=1.0),
            catalog=catalog,
            synapses=[q_evidence("mock/cheap-fast", 0.99)],  # would win without pin
        )
        assert ok.status == "selected"
        assert ok.selected_model == "mock/premium"
        assert ok.reason == "manifest_pinned"

        blocked = select_cheapest_viable(
            selection_request(pinned_model="mock/premium", tenant_id="unknown-tenant"),
            catalog=[
                # Rebuild mock/premium restricted to commerce only for this case
                ModelCatalogEntry(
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

    def test_missing_quality_signal_uses_default_safe_model(
        self, catalog: list[ModelCatalogEntry]
    ) -> None:
        """Missing learned evidence keeps the configured safe model authoritative."""
        result = select_cheapest_viable(
            selection_request(
                default_safe_model="mock/premium", quality_threshold=0.7, max_cost_usd=0.05
            ),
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
            selection_request(
                default_safe_model="mock/premium", quality_threshold=0.99, max_cost_usd=0.05
            ),
            catalog=catalog,
            synapses=[],
        )
        assert high.status == "selected"
        assert high.selected_model == "mock/premium"
        assert high.reason == "insufficient_evidence"

    def test_safe_model_downgrades_when_viable_quality_is_over_budget(
        self, catalog: list[ModelCatalogEntry]
    ) -> None:
        """A budget-compliant safe model is selected instead of rejecting the request."""
        result = select_cheapest_viable(
            selection_request(
                quality_threshold=0.9,
                max_cost_usd=0.01,
                default_safe_model="mock/balanced",
            ),
            catalog=catalog,
            synapses=[
                q_evidence("mock/cheap-fast", 0.4),
                q_evidence("mock/balanced", 0.5),
                q_evidence("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        assert result.reason == "insufficient_evidence_or_budget"
        assert result.fallback_reason == "insufficient_evidence_or_budget"

    def test_federated_binding_is_preserved_by_public_selection_seam(
        self, catalog: list[ModelCatalogEntry]
    ) -> None:
        """Public selection carries graph-scoped federated context without altering ranking."""
        binding = FederatedBindingContext(
            binding="federated:search",
            graph_id="commerce_enrichment",
            node_id="search-node",
            tool_result={"source": "federated"},
        )
        request = selection_request(quality_threshold=0.6)
        unbound = select_cheapest_viable(
            request,
            catalog=catalog,
            synapses=[q_evidence("mock/cheap-fast", 0.9), q_evidence("mock/balanced", 0.9)],
        )
        result = select_cheapest_viable(
            selection_request(quality_threshold=0.6, federated_binding=binding),
            catalog=catalog,
            synapses=[q_evidence("mock/cheap-fast", 0.9), q_evidence("mock/balanced", 0.9)],
        )
        assert result.status == unbound.status == "selected"
        assert result.selected_model == "mock/cheap-fast"
        assert result.selected_model == unbound.selected_model
        assert result.estimated_cost_usd == unbound.estimated_cost_usd
        assert result.candidates == unbound.candidates
        assert result.federated_binding == binding
        metadata_binding = result.to_metadata()["federated_binding"]
        assert isinstance(metadata_binding, dict)
        assert metadata_binding["graph_id"] == "commerce_enrichment"

    def test_equal_cost_candidates_use_quality_then_model_id_tiebreak(
        self, catalog: list[ModelCatalogEntry]
    ) -> None:
        """Equal-cost candidates resolve deterministically by quality, then model ID."""
        base = catalog[0]
        tied_catalog = [
            ModelCatalogEntry(
                model_id="mock/a",
                provider=base.provider,
                input_cost_per_1k=base.input_cost_per_1k,
                output_cost_per_1k=base.output_cost_per_1k,
                latency_class=base.latency_class,
                context_limit=base.context_limit,
                quality_floor=base.quality_floor,
                allowed_tenants=base.allowed_tenants,
                allowed_features=base.allowed_features,
                capabilities=base.capabilities,
                policy_class=base.policy_class,
            ),
            ModelCatalogEntry(
                model_id="mock/b",
                provider=base.provider,
                input_cost_per_1k=base.input_cost_per_1k,
                output_cost_per_1k=base.output_cost_per_1k,
                latency_class=base.latency_class,
                context_limit=base.context_limit,
                quality_floor=base.quality_floor,
                allowed_tenants=base.allowed_tenants,
                allowed_features=base.allowed_features,
                capabilities=base.capabilities,
                policy_class=base.policy_class,
            ),
        ]
        quality_winner = select_cheapest_viable(
            selection_request(quality_threshold=0.6),
            catalog=tied_catalog,
            synapses=[q_evidence("mock/a", 0.8), q_evidence("mock/b", 0.9)],
        )
        model_id_winner = select_cheapest_viable(
            selection_request(quality_threshold=0.6),
            catalog=tied_catalog,
            synapses=[q_evidence("mock/a", 0.9), q_evidence("mock/b", 0.9)],
        )
        assert quality_winner.selected_model == "mock/b"
        assert model_id_winner.selected_model == "mock/a"

    def test_unknown_q_model_ids_are_reported_not_ranked(
        self, catalog: list[ModelCatalogEntry]
    ) -> None:
        result = select_cheapest_viable(
            selection_request(quality_threshold=0.6),
            catalog=catalog,
            synapses=[q_evidence("not-in-catalog", 1.0), q_evidence("mock/cheap-fast", 0.8)],
        )
        assert result.selected_model == "mock/cheap-fast"
        assert result.ignored_q_evidence_count == 1
        assert result.to_metadata()["ignored_q_evidence_count"] == 1


pytestmark = pytest.mark.ordinary
