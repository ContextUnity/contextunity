"""Tests for Router Content platform tools — universal LLM capabilities.

Phase 5b: These tests validate the contract for 6 universal content tools
that have ZERO domain imports (no commerce/, news_engine/).

Config security: frozen=True, extra=forbid, bounded fields.
Scope security: all require router:execute.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.router.cortex.graphs.compiler.platform_registry import (
    PlatformToolRegistry,
)

# ── Config Schema Tests ─────────────────────────────────────────────


class TestClassifyConfig:
    """ClassifyConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ClassifyConfig,
        )

        config = ClassifyConfig()
        assert config.taxonomy_key == "taxonomy"
        assert config.input_key == "input_text"
        assert config.output_key == "classification_result"
        assert config.response_format == "json"
        assert config.confidence_threshold == 0.7
        assert config.temperature == 0.0

    def test_frozen(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ClassifyConfig,
        )

        config = ClassifyConfig()
        with pytest.raises(ValidationError):
            config.temperature = 0.5  # type: ignore[misc]

    def test_forbid_extra(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ClassifyConfig,
        )

        with pytest.raises(ValidationError):
            ClassifyConfig(unknown_field="bad")  # type: ignore[call-arg]

    def test_confidence_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ClassifyConfig,
        )

        ClassifyConfig(confidence_threshold=0.0)  # lower bound
        ClassifyConfig(confidence_threshold=1.0)  # upper bound

        with pytest.raises(ValidationError):
            ClassifyConfig(confidence_threshold=-0.1)

        with pytest.raises(ValidationError):
            ClassifyConfig(confidence_threshold=1.1)

    def test_temperature_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ClassifyConfig,
        )

        ClassifyConfig(temperature=0.0)
        ClassifyConfig(temperature=2.0)

        with pytest.raises(ValidationError):
            ClassifyConfig(temperature=-0.1)

        with pytest.raises(ValidationError):
            ClassifyConfig(temperature=2.1)


class TestGenerateContentConfig:
    """GenerateContentConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            GenerateContentConfig,
        )

        config = GenerateContentConfig()
        assert config.input_key == "content_input"
        assert config.output_key == "generated_content"
        assert config.language == "en"
        assert config.max_tokens == 4096
        assert config.temperature == 0.7

    def test_max_tokens_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            GenerateContentConfig,
        )

        GenerateContentConfig(max_tokens=64)
        GenerateContentConfig(max_tokens=32768)

        with pytest.raises(ValidationError):
            GenerateContentConfig(max_tokens=63)

        with pytest.raises(ValidationError):
            GenerateContentConfig(max_tokens=32769)


class TestReviewContentConfig:
    """ReviewContentConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ReviewContentConfig,
        )

        config = ReviewContentConfig()
        assert config.strict_mode is True
        assert config.language == "en"
        assert config.temperature == 0.1

    def test_frozen(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            ReviewContentConfig,
        )

        config = ReviewContentConfig()
        with pytest.raises(ValidationError):
            config.strict_mode = False  # type: ignore[misc]


class TestFilterContentConfig:
    """FilterContentConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            FilterContentConfig,
        )

        config = FilterContentConfig()
        assert config.criteria_key == "filter_criteria"
        assert config.pass_threshold == 0.5

    def test_threshold_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            FilterContentConfig,
        )

        with pytest.raises(ValidationError):
            FilterContentConfig(pass_threshold=1.1)


class TestPlanContentConfig:
    """PlanContentConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            PlanContentConfig,
        )

        config = PlanContentConfig()
        assert config.max_items == 20
        assert config.strategy == "editorial"
        assert config.temperature == 0.3

    def test_max_items_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            PlanContentConfig,
        )

        PlanContentConfig(max_items=1)
        PlanContentConfig(max_items=500)

        with pytest.raises(ValidationError):
            PlanContentConfig(max_items=0)

        with pytest.raises(ValidationError):
            PlanContentConfig(max_items=501)

    def test_strategy_enum(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            PlanContentConfig,
        )

        PlanContentConfig(strategy="editorial")
        PlanContentConfig(strategy="chronological")
        PlanContentConfig(strategy="priority")

        with pytest.raises(ValidationError):
            PlanContentConfig(strategy="random")  # type: ignore[arg-type]


class TestMatchSemanticConfig:
    """MatchSemanticConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            MatchSemanticConfig,
        )

        config = MatchSemanticConfig()
        assert config.threshold == 0.7
        assert config.max_candidates == 50
        assert config.temperature == 0.0

    def test_max_candidates_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            MatchSemanticConfig,
        )

        MatchSemanticConfig(max_candidates=1)
        MatchSemanticConfig(max_candidates=1000)

        with pytest.raises(ValidationError):
            MatchSemanticConfig(max_candidates=0)

        with pytest.raises(ValidationError):
            MatchSemanticConfig(max_candidates=1001)


# ── Registration Tests ───────────────────────────────────────────────


class TestContentToolRegistration:
    """All 6 content tools must register successfully."""

    def test_register_all_content_tools(self):
        """register_router_content_tools populates registry with 6 tools."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        expected = [
            "router_classify",
            "router_generate_content",
            "router_review_content",
            "router_filter_content",
            "router_plan_content",
            "router_match_semantic",
        ]
        for binding in expected:
            assert registry.has(binding), f"Missing tool: {binding}"

    def test_all_tools_require_execute_scope(self):
        """Every content tool requires router:execute scope."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        for binding in registry.list_bindings():
            if binding.startswith("router_"):
                reg = registry.get(binding)
                assert "router:execute" in reg.required_scopes, (
                    f"{binding} missing router:execute scope"
                )

    def test_all_tools_have_router_service_prefix(self):
        """Every content tool has service_prefix='router'."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        for binding in registry.list_bindings():
            reg = registry.get(binding)
            assert reg.service_prefix == "router", (
                f"{binding} has wrong prefix: {reg.service_prefix}"
            )

    def test_no_duplicate_registration(self):
        """Second registration of same tools raises PlatformServiceError."""
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        with pytest.raises(PlatformServiceError):
            register_router_content_tools(registry)


# ── Config Validation via Registry ───────────────────────────────────


class TestContentToolConfigValidation:
    """Registry.validate_config works for all content tools."""

    def test_classify_valid_config(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        config = registry.validate_config("router_classify", {"taxonomy_key": "my_taxonomy"})
        assert config.taxonomy_key == "my_taxonomy"  # type: ignore[attr-defined]

    def test_classify_invalid_config_rejected(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        with pytest.raises(PlatformServiceError):
            registry.validate_config("router_classify", {"unknown_key": "bad"})

    def test_generate_content_valid_config(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        config = registry.validate_config("router_generate_content", {"language": "uk"})
        assert config.language == "uk"  # type: ignore[attr-defined]

    def test_match_semantic_bounds_validation(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        with pytest.raises(PlatformServiceError):
            registry.validate_config("router_match_semantic", {"max_candidates": 0})


# ── Scope Enforcement Tests ──────────────────────────────────────────


class TestContentToolScopeEnforcement:
    """Token scope checking works for content tools."""

    def test_missing_token_raises_security_error(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        with pytest.raises(SecurityError):
            registry.check_scopes("router_classify", None)

    def test_missing_scope_raises_security_error(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        class FakeToken:
            permissions = ["brain:read"]

        with pytest.raises(SecurityError):
            registry.check_scopes("router_classify", FakeToken())

    def test_valid_scope_passes(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_content import (
            register_router_content_tools,
        )

        registry = PlatformToolRegistry()
        register_router_content_tools(registry)

        class FakeToken:
            permissions = ["router:execute"]

        # Should not raise
        registry.check_scopes("router_classify", FakeToken())
        registry.check_scopes("router_generate_content", FakeToken())
        registry.check_scopes("router_match_semantic", FakeToken())


# ── Template Loading Tests ───────────────────────────────────────────


class TestDomainTemplateLoading:
    """New YAML templates load and validate via template_loader."""

    def test_gardener_template_loads(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("gardener")
        assert template.name == "gardener"
        assert len(template.nodes) == 4

    def test_gardener_has_expected_nodes(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("gardener")
        node_names = [n.name for n in template.nodes]
        assert "fetch_products" in node_names
        assert "deterministic_pass" in node_names
        assert "classify" in node_names
        assert "write_results" in node_names

    def test_gardener_classify_uses_router_classify(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("gardener")
        classify_node = next(n for n in template.nodes if n.name == "classify")
        assert classify_node.tool_binding == "router_classify"
        assert classify_node.type == "platform"

    def test_enricher_template_loads(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("enricher")
        assert template.name == "enricher"
        assert len(template.nodes) == 3

    def test_enricher_has_expected_tool_bindings(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("enricher")
        bindings = {n.name: n.tool_binding for n in template.nodes}
        assert bindings["enrich"] == "router_generate_content"
        assert bindings["review"] == "router_review_content"

    def test_news_pipeline_template_loads(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("news_pipeline")
        assert template.name == "news_pipeline"
        assert len(template.nodes) == 5

    def test_news_pipeline_has_expected_nodes(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("news_pipeline")
        node_names = [n.name for n in template.nodes]
        assert "harvest" in node_names
        assert "filter" in node_names
        assert "plan" in node_names
        assert "generate" in node_names
        assert "store" in node_names

    def test_news_pipeline_filter_uses_router_filter_content(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("news_pipeline")
        filter_node = next(n for n in template.nodes if n.name == "filter")
        assert filter_node.tool_binding == "router_filter_content"
        assert filter_node.type == "platform"

    def test_all_templates_have_edges(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        for name in ("gardener", "enricher", "news_pipeline"):
            template = load_template(name)
            assert len(template.edges) > 0, f"{name} template has no edges"

    def test_all_templates_have_config(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        for name in ("gardener", "enricher", "news_pipeline"):
            template = load_template(name)
            assert template.config is not None, f"{name} template has no config"
            assert template.config.timeout > 0
